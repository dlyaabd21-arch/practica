from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponseBadRequest
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.http import require_POST
from django import forms

import secrets
from datetime import timedelta

# Модели
from pracapp.models import (
    AppUser,
    Organization,
    MasterProfile,
    Service, WorkSchedule,
    # Если позже добавишь графики/записи/отзывы — раскомментируй
    # WorkSchedule,
    # Appointment,
    # Review,
)

# Если в будущем будешь использовать login_required (рекомендую добавить)
# from django.contrib.auth.decorators import login_required


def login_view(request):
    if hasattr(request, 'current_user') and request.current_user:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = AppUser.objects.filter(username=username).first()

        if not user:
            return render(request, 'login.html', {'error': 'Пользователь не найден'})

        if not user.check_password(password):
            return render(request, 'login.html', {'error': 'Неверный пароль'})

        if not user.is_active:
            return render(request, 'login.html', {'error': 'Аккаунт заблокирован'})

        # === ИСПРАВЛЕНИЕ ЗДЕСЬ ===
        user.create_session_token()   # просто вызываем
        user.save()
        token = user.session_token    # берём уже сгенерированный токен

        response = redirect('dashboard')
        response.set_cookie(
            'session_token',
            token,
            max_age=60 * 60 * 24 * 7,   # 7 дней
            httponly=True,
            samesite='Lax'
        )
        return response

    return render(request, 'login.html', {})


def logout_view(request):
    if hasattr(request, 'current_user') and request.current_user:
        user = request.current_user
        user.session_token = None
        user.token_expires = None
        user.save()

    response = redirect('login')
    response.delete_cookie('session_token')
    return response


from django.shortcuts import render, redirect
from django.utils.text import slugify
import secrets
# ... другие импорты, которые уже есть ...

def dashboard_view(request):
    if not hasattr(request, 'current_user') or not request.current_user:
        return redirect('login')

    user = request.current_user

    # Базовый контекст — всегда передаём
    context = {
        'current_user': user,
        'organization': None,
        'invite_token': None,
        'invite_link': None,
        'has_organization': False,
        'stats': {
            'organizations': 0,
            'masters': 0,
            'total_users': 0,
        },
    }

    if user.role == 'OWNER':
        # Берём первую организацию владельца (по related_name='owned_organizations')
        org = user.owned_organizations.first()

        if org:
            context['has_organization'] = True
            context['organization'] = org

            context['stats']['organizations'] = 1
            context['stats']['masters'] = org.masters.count()
            context['stats']['total_users'] = org.masters.count() + 1  # + владелец

            # Если токена нет — генерируем новый (поле invite_token_expires у тебя НЕТ — не трогаем)
            if not org.invite_token:
                org.invite_token = secrets.token_urlsafe(40)
                org.save(update_fields=['invite_token'])

            context['invite_token'] = org.invite_token
            context['invite_link'] = request.build_absolute_uri(
                f"/register/master/{org.invite_token}/"
            )

        # Если организации нет — статистика минимальная
        else:
            context['stats']['total_users'] = 1

    elif user.role == 'MASTER':
        try:
            profile = user.masterprofile
            org = profile.organization

            context['organization'] = org
            context['stats']['organizations'] = 1
            context['stats']['masters'] = org.masters.count()
            context['stats']['total_users'] = org.masters.count() + 1

        except (MasterProfile.DoesNotExist, AttributeError):
            context['stats']['total_users'] = 1

    else:
        # ADMIN / CLIENT / другие — глобально
        context['stats']['organizations'] = Organization.objects.count()
        context['stats']['masters'] = MasterProfile.objects.count()
        context['stats']['total_users'] = AppUser.objects.filter(
            role__in=['OWNER', 'MASTER']
        ).count()

    return render(request, 'dashboard.html', context)

def register_owner(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        org_name  = request.POST.get('org_name', '').strip()
        email     = request.POST.get('email', '').strip() or None
        phone     = request.POST.get('phone', '').strip() or None

        errors = []

        if not username or len(username) < 4:
            errors.append("Логин должен быть минимум 4 символа")
        if AppUser.objects.filter(username=username).exists():
            errors.append("Этот логин уже занят")

        if not password or len(password) < 8:
            errors.append("Пароль минимум 8 символов")

        if not org_name:
            errors.append("Название организации обязательно")

        if errors:
            return render(request, 'pracapp/register_owner.html', {
                'errors': errors,
                'form_data': request.POST
            })

        # ────────────────────────────────────────────────
        # ВРЕМЕННО для отладки — показываем полную ошибку
        try:
            with transaction.atomic():
                user = AppUser(
                    username=username,
                    email=email,
                    phone=phone,
                    role='OWNER',
                )
                user.set_password(password)
                user.create_session_token()
                user.save()

                from django.utils.text import slugify
                import secrets

                org = Organization(
                    name=org_name,
                    owner=user,
                    slug=slugify(org_name) + '-' + secrets.token_hex(4),
                )
                org.generate_invite_token()   # ← здесь может быть проблема, если метода нет
                org.save()

            response = redirect('dashboard')
            response.set_cookie(
                'session_token',
                user.session_token,
                max_age=60*60*24*7,
                httponly=True,
                samesite='Lax',
            )
            return response

        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print("═" * 80)
            print("ОШИБКА ПРИ РЕГИСТРАЦИИ:")
            print(tb)
            print("═" * 80)
            return render(request, 'pracapp/register_owner.html', {
                'errors': [f"Внутренняя ошибка: {str(e)}"],
                'debug_traceback': tb,   # можно вывести в шаблон для удобства
            })
        # ────────────────────────────────────────────────

    return render(request, 'pracapp/register_owner.html', {})

def register_master(request, token):
    # Ищем организацию по токену
    try:
        org = Organization.objects.get(invite_token=token)
    except Organization.DoesNotExist:
        return render(request, 'pracapp/register_master.html', {
            'error': 'Пригласительная ссылка недействительна или истекла. Попросите владельца организации отправить новую.'
        })

    # Проверяем, что пользователь уже не залогинен (чтобы не путать сессии)
    if hasattr(request, 'current_user') and request.current_user:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        email    = request.POST.get('email', '').strip() or None
        phone    = request.POST.get('phone', '').strip() or None

        errors = []

        if len(username) < 4:
            errors.append("Логин минимум 4 символа")
        if AppUser.objects.filter(username=username).exists():
            errors.append("Логин уже занят")

        if len(password) < 8:
            errors.append("Пароль минимум 8 символов")

        if errors:
            return render(request, 'pracapp/register_master.html', {
                'errors': errors,
                'form_data': request.POST,
                'org_name': org.name,
            })

        try:
            with transaction.atomic():
                # Создаём пользователя-мастера
                user = AppUser(
                    username=username,
                    email=email,
                    phone=phone,
                    role='MASTER',
                )
                user.set_password(password)
                user.create_session_token()
                user.save()

                # Создаём профиль мастера
                MasterProfile.objects.create(
                    user=user,
                    organization=org,
                    # position, experience_years, bio — пока пустые, можно добавить поля в форму позже
                )

            # Автологин
            response = redirect('dashboard')
            response.set_cookie(
                'session_token',
                user.session_token,
                max_age=60*60*24*7,
                httponly=True,
                samesite='Lax'
            )
            return response

        except Exception as e:
            return render(request, 'pracapp/register_master.html', {
                'error': f'Ошибка при регистрации: {str(e)}',
                'org_name': org.name,
            })

    # GET — показываем форму
    return render(request, 'pracapp/register_master.html', {
        'org_name': org.name,
    })

def organization_masters_list(request):
    if not hasattr(request, 'current_user') or not request.current_user:
        return redirect('login')

    user = request.current_user

    if user.role != 'OWNER':
        return render(request, 'pracapp/error.html', {
            'error': 'Доступ запрещён. Эта страница только для владельцев организаций.'
        })

    org = user.owned_organizations.first()

    if not org:
        return render(request, 'pracapp/error.html', {
            'error': 'У вас ещё нет организации.'
        })

    masters = MasterProfile.objects.filter(organization=org).select_related('user')

    context = {
        'current_user': user,
        'organization': org,
        'masters': masters,
    }

    return render(request, 'pracapp/organization_masters.html', context)

def organization_masters_list(request):
    if not hasattr(request, 'current_user') or not request.current_user:
        return redirect('login')

    user = request.current_user
    if user.role != 'OWNER':
        messages.error(request, "Доступ запрещён")
        return redirect('dashboard')

    org = user.owned_organizations.first()
    if not org:
        messages.error(request, "У вас нет организации")
        return redirect('dashboard')

    # Фильтрация и поиск
    queryset = MasterProfile.objects.filter(organization=org).select_related('user')

    q = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')

    if q:
        queryset = queryset.filter(
            Q(user__username__icontains=q) |
            Q(user__email__icontains=q) |
            Q(user__phone__icontains=q)
        )

    if status == 'active':
        queryset = queryset.filter(user__is_active=True)
    elif status == 'inactive':
        queryset = queryset.filter(user__is_active=False)

    context = {
        'current_user': user,
        'organization': org,
        'masters': queryset.order_by('user__username'),
        'q': q,
        'status': status,
    }

    return render(request, 'pracapp/organization_masters.html', context)


@require_POST
def master_toggle_active(request, master_id):
    user = request.current_user
    if user.role != 'OWNER':
        return HttpResponseBadRequest("Доступ запрещён")

    master_profile = get_object_or_404(MasterProfile, id=master_id, organization__owner=user)
    master_user = master_profile.user

    master_user.is_active = not master_user.is_active
    master_user.save(update_fields=['is_active'])

    status_text = "активирован" if master_user.is_active else "заблокирован"
    messages.success(request, f"Мастер {master_user.username} {status_text}")

    return redirect('organization_masters')


@require_POST
def master_delete(request, master_id):
    user = request.current_user
    if user.role != 'OWNER':
        return HttpResponseBadRequest("Доступ запрещён")

    master_profile = get_object_or_404(MasterProfile, id=master_id, organization__owner=user)
    username = master_profile.user.username

    # Удаляем профиль и пользователя
    master_profile.delete()
    master_profile.user.delete()

    messages.success(request, f"Мастер {username} удалён")
    return redirect('organization_masters')

# в views.py

class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ['name', 'description', 'price', 'duration_minutes', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Например: Классический маникюр'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Подробное описание услуги...'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': '1500.00'}),
            'duration_minutes': forms.NumberInput(attrs={'class': 'form-control', 'min': '1', 'placeholder': '60'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


def organization_services_list(request):
    user = request.current_user
    if user.role != 'OWNER':
        messages.error(request, "Доступ только для владельца")
        return redirect('dashboard')

    org = user.owned_organizations.first()
    if not org:
        messages.error(request, "Организация не найдена")
        return redirect('dashboard')

    q = request.GET.get('q', '').strip()
    queryset = org.services.all()

    if q:
        queryset = queryset.filter(
            Q(name__icontains=q) | Q(description__icontains=q)
        )

    context = {
        'current_user': user,
        'organization': org,
        'services': queryset.order_by('name'),
        'q': q,
    }
    return render(request, 'pracapp/organization_services.html', context)


def organization_service_create(request):
    user = request.current_user
    if user.role != 'OWNER':
        return redirect('dashboard')

    org = user.owned_organizations.first()
    if not org:
        messages.error(request, "Сначала создайте организацию")
        return redirect('dashboard')

    if request.method == 'POST':
        form = ServiceForm(request.POST)
        if form.is_valid():
            service = form.save(commit=False)
            service.organization = org
            service.save()
            messages.success(request, f"Услуга «{service.name}» добавлена")
            return redirect('organization_services')
    else:
        form = ServiceForm()

    return render(request, 'pracapp/service_form.html', {
        'form': form,
        'title': 'Добавить услугу',
        'organization': org,
    })


def organization_service_update(request, service_id):
    user = request.current_user
    if user.role != 'OWNER':
        return redirect('dashboard')

    service = get_object_or_404(Service, id=service_id, organization__owner=user)

    if request.method == 'POST':
        form = ServiceForm(request.POST, instance=service)
        if form.is_valid():
            form.save()
            messages.success(request, f"Услуга «{service.name}» обновлена")
            return redirect('organization_services')
    else:
        form = ServiceForm(instance=service)

    return render(request, 'pracapp/service_form.html', {
        'form': form,
        'title': f'Редактировать услугу «{service.name}»',
        'organization': service.organization,
    })


@require_POST
def organization_service_delete(request, service_id):
    user = request.current_user
    if user.role != 'OWNER':
        messages.error(request, "Доступ запрещён")
        return redirect('dashboard')

    service = get_object_or_404(Service, id=service_id, organization__owner=user)
    name = service.name
    service.delete()
    messages.success(request, f"Услуга «{name}» удалена")

    return redirect('organization_services')

class ScheduleForm(forms.ModelForm):
    class Meta:
        model = WorkSchedule
        fields = ['is_working_day', 'start_time', 'end_time']
        widgets = {
            'start_time': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
            'end_time': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
            'is_working_day': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        is_working = cleaned_data.get('is_working_day')
        start = cleaned_data.get('start_time')
        end = cleaned_data.get('end_time')

        if is_working:
            if not start:
                self.add_error('start_time', "Укажите время начала")
            if not end:
                self.add_error('end_time', "Укажите время окончания")
            if start and end and end <= start:
                self.add_error('end_time', "Конец должен быть позже начала")

        return cleaned_data


def master_schedule(request):
    user = request.current_user
    if user.role != 'MASTER':
        messages.error(request, "Доступ только для мастеров")
        return redirect('dashboard')

    try:
        profile = user.masterprofile
    except MasterProfile.DoesNotExist:
        messages.error(request, "Профиль мастера не найден")
        return redirect('dashboard')

    org = profile.organization

    # Получаем существующие записи графика
    existing_schedules = {s.day_of_week: s for s in profile.schedules.all()}

    # Создаём список для 7 дней (если записи нет — пустой объект)
    schedules = []
    for day in range(7):
        sched = existing_schedules.get(day)
        if sched is None:
            sched = WorkSchedule(master=profile, day_of_week=day)  # не сохраняем!
        schedules.append(sched)

    context = {
        'current_user': user,
        'organization': org,
        'profile': profile,
        'schedules': schedules,  # ← теперь список, а не словарь
        'days': range(7),  # можно убрать, если не нужен
    }

    # Обработка POST (сохранение одного дня)
    if request.method == 'POST':
        day = int(request.POST.get('day_of_week'))
        # Находим или создаём запись
        sched, created = WorkSchedule.objects.get_or_create(
            master=profile,
            day_of_week=day
        )
        form = ScheduleForm(request.POST, instance=sched)
        if form.is_valid():
            form.save()
            messages.success(request, f"График на {sched.get_day_of_week_display()} обновлён")
            return redirect('master_schedule')
        else:
            messages.error(request, "Ошибка в данных")
            context['form_errors'] = form.errors  # если хочешь показать ошибки

    return render(request, 'pracapp/master_schedule.html', context)

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q
from pracapp.models import Appointment

def master_appointments(request):
    user = request.current_user
    if user.role != 'MASTER':
        messages.error(request, "Доступ только для мастеров")
        return redirect('dashboard')

    try:
        profile = user.masterprofile
    except MasterProfile.DoesNotExist:
        messages.error(request, "Профиль мастера не найден")
        return redirect('dashboard')

    # Фильтры
    q = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')

    queryset = Appointment.objects.filter(master=profile).order_by('-start_datetime')

    if q:
        queryset = queryset.filter(
            Q(client_name__icontains=q) |
            Q(client_phone__icontains=q) |
            Q(comment__icontains=q)
        )

    if status:
        queryset = queryset.filter(status=status)

    if date_from:
        queryset = queryset.filter(start_datetime__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(start_datetime__date__lte=date_to)

    context = {
        'current_user': user,
        'appointments': queryset,
        'q': q,
        'status': status,
        'date_from': date_from,
        'date_to': date_to,
        'statuses': Appointment.STATUS_CHOICES,
    }
    return render(request, 'pracapp/master_appointments.html', context)


@require_POST
def appointment_confirm(request, pk):
    user = request.current_user
    if user.role != 'MASTER':
        return HttpResponseBadRequest()

    appointment = get_object_or_404(Appointment, pk=pk, master__user=user)
    appointment.status = 'CONFIRMED'
    appointment.save()
    messages.success(request, f"Запись {appointment.id} подтверждена")
    return redirect('master_appointments')


@require_POST
def appointment_cancel(request, pk):
    user = request.current_user
    if user.role != 'MASTER':
        return HttpResponseBadRequest()

    appointment = get_object_or_404(Appointment, pk=pk, master__user=user)
    appointment.status = 'CANCELLED'
    appointment.save()
    messages.success(request, f"Запись {appointment.id} отменена")
    return redirect('master_appointments')


def master_services(request, master_id):
    """
    Страница редактирования специализаций (услуг) конкретного мастера.
    Доступна только владельцу организации, к которой привязан мастер.
    """
    # Проверяем, что пользователь — владелец организации
    current_user = request.current_user
    if not current_user or current_user.role != 'OWNER':
        messages.error(request, "Доступ запрещён. Только для владельцев организаций.")
        return redirect('dashboard')

    # Ищем профиль мастера по user_id (потому что pk = user_id)
    master_profile = get_object_or_404(
        MasterProfile,
        user_id=master_id,  # ← КЛЮЧЕВОЕ ИСПРАВЛЕНИЕ: user_id, а не id
        organization__owner=current_user  # только мастера этой организации
    )

    organization = master_profile.organization
    all_services = organization.services.filter(is_active=True).order_by('name')

    if request.method == 'POST':
        selected_service_ids = request.POST.getlist('services')  # список id услуг
        try:
            # Очищаем старые связи и устанавливаем новые
            master_profile.specializations.set(selected_service_ids)
            messages.success(
                request,
                f"Специализации мастера {master_profile.user.username} успешно обновлены"
            )
        except Exception as e:
            messages.error(request, f"Ошибка при сохранении: {str(e)}")

        return redirect('organization_masters')

    # GET — показываем форму
    context = {
        'current_user': current_user,
        'master': master_profile,
        'organization': organization,
        'all_services': all_services,
        'current_specializations': master_profile.specializations.all(),
    }

    return render(request, 'pracapp/master_services.html', context)

def admin_dashboard(request):
    if not (hasattr(request, 'current_user') and request.current_user.role == 'ADMIN'):
        messages.error(request, "Доступ только для администратора платформы")
        return redirect('dashboard')

    stats = {
        'organizations': Organization.objects.count(),
        'owners': AppUser.objects.filter(role='OWNER').count(),
        'masters': MasterProfile.objects.count(),
        'services': Service.objects.count(),
    }

    context = {
        'current_user': request.current_user,
        'stats': stats,
    }
    return render(request, 'pracapp/admin_dashboard.html', context)


# Организации
def admin_organizations(request):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    q = request.GET.get('q', '')
    organizations = Organization.objects.all().order_by('name')

    if q:
        organizations = organizations.filter(
            Q(name__icontains=q) | Q(owner__username__icontains=q)
        )

    context = {
        'current_user': request.current_user,
        'organizations': organizations,
        'q': q,
    }
    return render(request, 'pracapp/admin_organizations.html', context)


def admin_organization_create(request):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    if request.method == 'POST':
        name = request.POST.get('name')
        slug = request.POST.get('slug')
        owner_id = request.POST.get('owner')

        if not name or not owner_id:
            messages.error(request, "Заполните все обязательные поля")
            return redirect('admin_org_create')

        try:
            owner = AppUser.objects.get(id=owner_id, role='OWNER')
            org = Organization.objects.create(
                name=name,
                slug=slug or name.lower().replace(' ', '-'),
                owner=owner,
            )
            messages.success(request, f"Организация «{org.name}» создана")
            return redirect('admin_organizations')
        except AppUser.DoesNotExist:
            messages.error(request, "Владелец не найден или не имеет роли OWNER")
        except Exception as e:
            messages.error(request, str(e))

    owners = AppUser.objects.filter(role='OWNER')
    context = {
        'current_user': request.current_user,
        'owners': owners,
    }
    return render(request, 'pracapp/admin_org_form.html', context)


def admin_organization_update(request, org_id):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    org = get_object_or_404(Organization, id=org_id)

    if request.method == 'POST':
        name = request.POST.get('name')
        slug = request.POST.get('slug')
        owner_id = request.POST.get('owner')
        is_active = 'is_active' in request.POST

        if not name or not owner_id:
            messages.error(request, "Заполните все обязательные поля")
        else:
            try:
                owner = AppUser.objects.get(id=owner_id, role='OWNER')
                org.name = name
                org.slug = slug or name.lower().replace(' ', '-')
                org.owner = owner
                org.is_active = is_active
                org.save()
                messages.success(request, f"Организация «{org.name}» обновлена")
                return redirect('admin_organizations')
            except AppUser.DoesNotExist:
                messages.error(request, "Владелец не найден")
            except Exception as e:
                messages.error(request, str(e))

    owners = AppUser.objects.filter(role='OWNER')
    context = {
        'current_user': request.current_user,
        'organization': org,
        'owners': owners,
    }
    return render(request, 'pracapp/admin_org_form.html', context)


@require_POST
def admin_organization_delete(request, org_id):
    if request.current_user.role != 'ADMIN':
        return HttpResponseBadRequest()

    org = get_object_or_404(Organization, id=org_id)
    name = org.name
    org.delete()
    messages.success(request, f"Организация «{name}» удалена")
    return redirect('admin_organizations')


# Владельцы (OWNER)
def admin_owners(request):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    q = request.GET.get('q', '')
    owners = AppUser.objects.filter(role='OWNER').order_by('username')

    if q:
        owners = owners.filter(
            Q(username__icontains=q) |
            Q(email__icontains=q) |
            Q(phone__icontains=q)
        )

    context = {
        'current_user': request.current_user,
        'owners': owners,
        'q': q,
    }
    return render(request, 'pracapp/admin_owners.html', context)


# Мастера (всех организаций)
def admin_masters(request):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    q = request.GET.get('q', '')
    masters = MasterProfile.objects.select_related('user', 'organization').order_by('user__username')

    if q:
        masters = masters.filter(
            Q(user__username__icontains=q) |
            Q(organization__name__icontains=q)
        )

    context = {
        'current_user': request.current_user,
        'masters': masters,
        'q': q,
    }
    return render(request, 'pracapp/admin_masters.html', context)


# Услуги (всех организаций)
def admin_services(request):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    q = request.GET.get('q', '')
    services = Service.objects.select_related('organization').order_by('name')

    if q:
        services = services.filter(
            Q(name__icontains=q) |
            Q(organization__name__icontains=q)
        )

    context = {
        'current_user': request.current_user,
        'services': services,
        'q': q,
    }
    return render(request, 'pracapp/admin_services.html', context)

def admin_owner_create(request):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        password = request.POST.get('password')
        is_active = 'is_active' in request.POST

        if not username or not password:
            messages.error(request, "Логин и пароль обязательны")
            return redirect('admin_owner_create')

        if AppUser.objects.filter(username=username).exists():
            messages.error(request, "Логин уже занят")
            return redirect('admin_owner_create')

        try:
            owner = AppUser(
                username=username,
                email=email,
                phone=phone,
                role='OWNER',
                is_active=is_active,
            )
            owner.set_password(password)
            owner.save()
            messages.success(request, f"Владелец {username} создан")
            return redirect('admin_owners')
        except Exception as e:
            messages.error(request, str(e))

    context = {
        'current_user': request.current_user,
    }
    return render(request, 'pracapp/admin_owners_form.html', context)


def admin_owner_update(request, owner_id):
    if request.current_user.role != 'ADMIN':
        return redirect('dashboard')

    owner = get_object_or_404(AppUser, id=owner_id, role='OWNER')

    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        password = request.POST.get('password')
        is_active = 'is_active' in request.POST

        if not username:
            messages.error(request, "Логин обязателен")
        else:
            try:
                if AppUser.objects.filter(username=username).exclude(id=owner.id).exists():
                    messages.error(request, "Логин уже занят")
                else:
                    owner.username = username
                    owner.email = email
                    owner.phone = phone
                    owner.is_active = is_active
                    if password:
                        owner.set_password(password)
                    owner.save()
                    messages.success(request, f"Владелец {username} обновлён")
                    return redirect('admin_owners')
            except Exception as e:
                messages.error(request, str(e))

    context = {
        'current_user': request.current_user,
        'owner': owner,
    }
    return render(request, 'pracapp/admin_owners_form.html', context)