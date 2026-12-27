from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render

from .forms import ContactForm
from .models import GalleryImage, Service, TeamMember


def home(request):
    """Home page: restaurant description, services, contacts and feedback form."""
    context = {
        "services": Service.objects.filter(is_active=True),
        "contact_form": ContactForm(),
    }
    return render(request, "core/home.html", context)


def about(request):
    """About page: history, mission, values, team and gallery."""
    context = {
        "team_members": TeamMember.objects.filter(is_active=True),
        "gallery_images": GalleryImage.objects.filter(is_active=True),
    }
    return render(request, "core/about.html", context)


def contacts(request):
    """Contacts page with the public feedback form."""
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Спасибо! Ваше сообщение отправлено, мы скоро ответим.")
            return redirect("core:contacts")
    else:
        form = ContactForm()

    return render(request, "core/contacts.html", {"form": form})


def health(request):
    """Health-check endpoint for Docker and monitoring."""
    return JsonResponse({"status": "ok"})
