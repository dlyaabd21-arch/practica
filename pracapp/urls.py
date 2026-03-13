from django.urls import path
from pracapp import views
urlpatterns = [
    path('', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('register/owner/', views.register_owner, name='register_owner'),
    path('register/master/<str:token>/', views.register_master, name='register_master'),
    path('organization/masters/', views.organization_masters_list, name='organization_masters'),
    # Список + поиск + фильтры
    path('organization/masters/', views.organization_masters_list, name='organization_masters'),
    # Блокировка / разблокировка
    path('organization/masters/<int:master_id>/toggle-active/', views.master_toggle_active, name='master_toggle_active'),
    # Удаление мастера
    path('organization/masters/<int:master_id>/delete/', views.master_delete, name='master_delete'),
    path('organization/services/', views.organization_services_list, name='organization_services'),
    path('organization/services/add/', views.organization_service_create, name='service_create'),
    path('organization/services/<int:service_id>/edit/', views.organization_service_update, name='service_update'),
    path('organization/services/<int:service_id>/delete/', views.organization_service_delete, name='service_delete'),
    path('master/schedule/', views.master_schedule, name='master_schedule'),
    path('master/appointments/', views.master_appointments, name='master_appointments'),
    path('master/appointment/<int:pk>/confirm/', views.appointment_confirm, name='appointment_confirm'),
    path('master/appointment/<int:pk>/cancel/', views.appointment_cancel, name='appointment_cancel'),
    path('organization/masters/<int:master_id>/services/', views.master_services, name='master_services'),
    path('admin/custom/', views.admin_dashboard, name='admin_dashboard'),
    path('admin/custom/organizations/', views.admin_organizations, name='admin_organizations'),
    path('admin/custom/organizations/add/', views.admin_organization_create, name='admin_org_create'),
    path('admin/custom/organizations/<int:org_id>/edit/', views.admin_organization_update, name='admin_org_update'),
    path('admin/custom/organizations/<int:org_id>/delete/', views.admin_organization_delete, name='admin_org_delete'),
    path('admin/custom/owners/', views.admin_owners, name='admin_owners'),
    path('admin/custom/masters/', views.admin_masters, name='admin_masters'),
    path('admin/custom/services/', views.admin_services, name='admin_services'),
    path('admin/custom/owners/add/', views.admin_owner_create, name='admin_owner_create'),
    path('admin/custom/owners/<int:owner_id>/edit/', views.admin_owner_update, name='admin_owner_update'),
]