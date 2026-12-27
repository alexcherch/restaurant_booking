from .models import SiteSettings


def site_settings(request):
    """Expose the singleton site settings to all templates."""
    return {"site_settings": SiteSettings.load()}
