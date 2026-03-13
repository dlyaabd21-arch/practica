import hashlib
import os
import secrets
import datetime
from django.db import models


# =============================================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ (Вместо django.contrib.auth.hashers)
# =============================================================================
def hash_password(password, salt=None):
    """
    Хеширует пароль используя PBKDF2 (как Django, но без зависимости).
    Возвращает строку вида 'algorithm$salt$hash'
    """
    if salt is None:
        salt = secrets.token_hex(16)

    # PBKDF2 с SHA256, 100000 итераций
    hash_obj = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000)
    hash_hex = hash_obj.hex()

    return f"pbkdf2_sha256${salt}${hash_hex}"


def check_password(password, stored_hash):
    """Сверяет пароль с хешем"""
    if not stored_hash:  # ← ДОБАВЬ ЭТУ ПРОВЕРКУ!
        return False
    try:
        algorithm, salt, _ = stored_hash.split('$', 2)
    except ValueError:
        return False
    if algorithm != 'pbkdf2_sha256':
        return False
    expected_hash = hash_password(password, salt)
    return secrets.compare_digest(expected_hash, stored_hash)


# =============================================================================
# 1. ПОЛЬЗОВАТЕЛИ (AppUser)
# =============================================================================
class AppUser(models.Model):
    """
    Полностью кастомная таблица пользователей.
    Никаких связей с auth_user.
    """
    ROLE_CHOICES = (
        ('ADMIN', 'Администратор платформы'),
        ('OWNER', 'Владелец организации'),
        ('MASTER', 'Мастер/Сотрудник'),
        ('CLIENT', 'Клиент'),
    )

    username = models.CharField(max_length=150, unique=True, db_index=True, verbose_name="Логин")
    email = models.EmailField(blank=True, null=True, verbose_name="Email")

    # Хеш пароля (строка)
    password_hash = models.CharField(max_length=128, verbose_name="Хеш пароля")

    phone = models.CharField(max_length=20, blank=True, null=True, verbose_name="Телефон")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='CLIENT', db_index=True)

    # Кастомная сессия
    session_token = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    token_expires = models.DateTimeField(blank=True, null=True)

    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def set_password(self, raw_password):
        """Сохраняет хеш пароля в БД"""
        self.password_hash = hash_password(raw_password)
        # Не делаем self.save() здесь, чтобы можно было создать пользователя одним запросом
        # Save вызывается явно после создания объекта

    def check_password(self, raw_password):
        """Проверяет пароль"""
        return check_password(raw_password, self.password_hash)

    def create_session_token(self):
        """Генерирует токен сессии"""
        self.session_token = secrets.token_urlsafe(32)
        self.token_expires = datetime.datetime.now() + datetime.timedelta(days=7)
        # Save вызывается явно

    def __str__(self):
        return f"{self.username} ({self.role})"

    class Meta:
        db_table = 'app_user'  # Имя таблицы в БД
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'


# =============================================================================
# 2. ОРГАНИЗАЦИИ
# =============================================================================
class Organization(models.Model):
    name = models.CharField(max_length=255, verbose_name="Название")
    slug = models.SlugField(unique=True, db_index=True, verbose_name="URL-слаг")

    owner = models.ForeignKey(
        AppUser,
        on_delete=models.CASCADE,
        related_name='owned_organizations',
        verbose_name="Владелец"
    )

    invite_token = models.CharField(max_length=64, unique=True, db_index=True, verbose_name="Токен приглашения")
    address = models.TextField(blank=True, null=True)
    settings_json = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    def generate_invite_token(self):
        """Генерирует новый токен приглашения и устанавливает срок действия (30 дней)"""
        self.invite_token = secrets.token_urlsafe(40)  # длинный и безопасный
        self.invite_token_expires = datetime.datetime.now() + datetime.timedelta(days=30)
        # save() вызываем явно позже

    def is_invite_token_valid(self):
        if not self.invite_token or not self.invite_token_expires:
            return False
        return self.invite_token_expires > datetime.datetime.now()

    class Meta:
        db_table = 'app_organization'
        verbose_name = 'Организация'
        verbose_name_plural = 'Организации'


# =============================================================================
# 3. УСЛУГИ
# =============================================================================
class Service(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='services',
        verbose_name="Организация"
    )
    name = models.CharField(max_length=255, verbose_name="Название услуги")
    description = models.TextField(blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Стоимость")
    duration_minutes = models.PositiveIntegerField(default=60)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.price} ₽)"

    class Meta:
        db_table = 'app_service'
        verbose_name = 'Услуга'
        verbose_name_plural = 'Услуги'


# =============================================================================
# 4. ПРОФИЛЬ МАСТЕРА
# =============================================================================
class MasterProfile(models.Model):
    user = models.OneToOneField(
        AppUser,
        on_delete=models.CASCADE,
        primary_key=True,
        verbose_name="Пользователь"
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='masters',
        verbose_name="Организация"
    )
    position = models.CharField(max_length=100, blank=True, verbose_name="Должность")
    experience_years = models.PositiveSmallIntegerField(default=0)
    bio = models.TextField(blank=True, null=True)
    is_verified = models.BooleanField(default=False, db_index=True)

    # Связь Многие-ко-Многим с услугами (специализация)
    specializations = models.ManyToManyField(
        Service,
        blank=True,
        related_name='masters',
        verbose_name="Специализация"
    )

    preferences = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Мастер {self.user.username}"

    class Meta:
        db_table = 'app_masterprofile'
        verbose_name = 'Профиль мастера'
        verbose_name_plural = 'Профили мастеров'


# =============================================================================
# 5. ГРАФИК РАБОТЫ
# =============================================================================
class WorkSchedule(models.Model):
    master = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name='schedules',
        verbose_name="Мастер"
    )
    day_of_week = models.PositiveSmallIntegerField(
        choices=[(i, name) for i, name in enumerate(['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'])],
        verbose_name="День недели"
    )
    start_time = models.TimeField(
        verbose_name="Начало",
        null=True,
        blank=True,  # ← добавь эти две строки
    )
    end_time = models.TimeField(
        verbose_name="Конец",
        null=True,
        blank=True,  # ← добавь
    )
    is_working_day = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.master.user.username} - {self.day_of_week}"

    class Meta:
        db_table = 'app_workschedule'
        verbose_name = 'График работы'
        verbose_name_plural = 'Графики работы'
        constraints = [
            models.UniqueConstraint(fields=['master', 'day_of_week'], name='unique_master_day'),
        ]


# =============================================================================
# 6. ЗАПИСИ (Appointment)
# =============================================================================
class Appointment(models.Model):
    STATUS_CHOICES = (
        ('NEW', 'Новая'),
        ('CONFIRMED', 'Подтверждена'),
        ('CANCELLED', 'Отменена'),
        ('COMPLETED', 'Выполнена'),
    )

    client = models.ForeignKey(
        AppUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='appointments',
        verbose_name="Клиент"
    )
    client_name = models.CharField(max_length=100, blank=True, verbose_name="Имя (гость)")
    client_phone = models.CharField(max_length=20, verbose_name="Телефон")

    master = models.ForeignKey(
        MasterProfile,
        on_delete=models.RESTRICT,
        related_name='appointments',
        verbose_name="Мастер"
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        related_name='appointments',
        verbose_name="Услуга"
    )

    start_datetime = models.DateTimeField(db_index=True, verbose_name="Начало")
    end_datetime = models.DateTimeField(verbose_name="Конец")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='NEW', db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    comment = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"Запись #{self.id} на {self.start_datetime}"

    class Meta:
        db_table = 'app_appointment'
        verbose_name = 'Запись'
        verbose_name_plural = 'Записи'
        ordering = ['-start_datetime']


# =============================================================================
# 7. ОТЗЫВЫ (Review)
# =============================================================================
class Review(models.Model):
    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.CASCADE,
        related_name='review',
        verbose_name="Запись"
    )
    client = models.ForeignKey(
        AppUser,
        on_delete=models.CASCADE,
        related_name='reviews',
        verbose_name="Клиент"
    )
    master = models.ForeignKey(
        MasterProfile,
        on_delete=models.CASCADE,
        related_name='reviews',
        verbose_name="Мастер"
    )
    rating = models.PositiveSmallIntegerField(
        choices=[(i, f"{i} звезда") for i in range(1, 6)],
        verbose_name="Оценка"
    )
    comment = models.TextField(blank=True, null=True)
    is_public = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Отзыв {self.rating} от {self.client.username}"

    class Meta:
        db_table = 'app_review'
        verbose_name = 'Отзыв'
        verbose_name_plural = 'Отзывы'
        constraints = [
            models.UniqueConstraint(fields=['appointment'], name='unique_review_per_appointment'),
        ]