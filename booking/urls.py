from django.urls import path

from . import views

app_name = "booking"

urlpatterns = [
    path("", views.BookingCreateView.as_view(), name="create"),
    path("tables/", views.AvailableTablesView.as_view(), name="available"),
    path("<int:pk>/", views.ReservationDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.ReservationEditView.as_view(), name="edit"),
    path("<int:pk>/cancel/", views.ReservationCancelView.as_view(), name="cancel"),
]
