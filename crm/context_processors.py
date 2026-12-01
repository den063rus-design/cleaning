from .models import City


def crm_context(request):
    cities = City.objects.filter(is_active=True)
    selected_city = request.GET.get("city") or request.session.get("city_id")
    if selected_city == "all":
        request.session.pop("city_id", None)
        selected_city = None
    if selected_city and selected_city.isdigit():
        request.session["city_id"] = selected_city
    else:
        selected_city = None
    return {"nav_cities": cities, "selected_city_id": selected_city}
