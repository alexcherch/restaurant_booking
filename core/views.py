from django.shortcuts import render


def home(request):
    """Home page of the restaurant."""
    return render(request, "core/home.html")
