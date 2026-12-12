from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("sign-in/", views.sign_in, name="sign_in"),
    path("forgot-password/", views.forgot_password, name="forgot_password"),
    path("reset-password/", views.reset_password, name="reset_password"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("password/", views.password, name="password"),
    path("workforce/", views.workforce, name="workforce"),
    path("workforce/<slug:slug>/", views.category, name="category"),
    path("apply/", views.apply, name="apply"),
    path("application-submitted/", views.application_submitted, name="application_submitted"),
    path("applications/<int:pk>/", views.application, name="application"),
    path("applications/<int:pk>/photo/", views.application_photo, name="application_photo"),
    path("manage/", views.manage, name="manage"),
    path("media/<slug:name>/", views.media, name="media"),
]

handler404 = "bigpath.views.not_found"
