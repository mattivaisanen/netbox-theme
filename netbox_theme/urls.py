from django.contrib.auth.decorators import login_not_required
from django.urls import path

from . import views

urlpatterns = [
    path('', views.ThemeView.as_view(), name='theme'),
    path('reset/', views.ThemeResetView.as_view(), name='theme_reset'),
    path('export/', views.ThemeExportView.as_view(), name='theme_export'),
    path('import/', views.ThemeImportView.as_view(), name='theme_import'),
    # The login page shows these, so they are open to everyone.
    path('logo/<str:slot>/', login_not_required(views.LogoView.as_view()), name='logo'),
    path('favicon/', login_not_required(views.FaviconView.as_view()), name='favicon'),
    path('font/<int:pk>/', login_not_required(views.FontView.as_view()), name='font'),
]
