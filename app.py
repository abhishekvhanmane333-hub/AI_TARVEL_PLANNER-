
import os
import io
import re
import html
import math
import time
import requests
import pandas as pd
import streamlit as st
import folium

from folium.plugins import MarkerCluster
from streamlit_folium import st_folium
from dotenv import load_dotenv
from groq import Groq

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
)

# =========================================================
# CONFIGURATION
# =========================================================

load_dotenv()

st.set_page_config(
    page_title="AI Smart Travel Planner",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded"
)

HEADERS = {
    "User-Agent": "AI-Smart-Travel-Planner/2.0 (personal travel planning app)"
}

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter"
]

# =========================================================
# CITY ALIASES
# Solapur location logic intentionally kept unchanged.
# =========================================================

CITY_ALIASES = {
    "solapur": "Solapur, Maharashtra, India",
    "solpaur": "Solapur, Maharashtra, India",
    "soalpaur": "Solapur, Maharashtra, India",
    "pune": "Pune, Maharashtra, India",
    "mumbai": "Mumbai, Maharashtra, India",
    "bombay": "Mumbai, Maharashtra, India",
    "nagpur": "Nagpur, Maharashtra, India",
    "nashik": "Nashik, Maharashtra, India",
    "thane": "Thane, Maharashtra, India",
    "sangli": "Sangli, Maharashtra, India",
    "kolhapur": "Kolhapur, Maharashtra, India",
    "satara": "Satara, Maharashtra, India",
    "aurangabad": "Chhatrapati Sambhajinagar, Maharashtra, India",
    "chhatrapati sambhajinagar": "Chhatrapati Sambhajinagar, Maharashtra, India",
    "latur": "Latur, Maharashtra, India",
    "baramati": "Baramati, Maharashtra, India",
    "panvel": "Panvel, Maharashtra, India",
    "navi mumbai": "Navi Mumbai, Maharashtra, India",
    "dadar": "Dadar, Mumbai, Maharashtra, India",
    "hadapsar": "Hadapsar, Pune, Maharashtra, India",
    "hinjewadi": "Hinjewadi, Pune, Maharashtra, India",
    "shivajinagar": "Shivajinagar, Pune, Maharashtra, India",
    "swargate": "Swargate, Pune, Maharashtra, India",
    "kothrud": "Kothrud, Pune, Maharashtra, India"
}

# =========================================================
# UI STYLING
# =========================================================

st.markdown("""
<style>
.stApp,[data-testid="stAppViewContainer"],[data-testid="stMain"] {
    background:#F1F5FB !important;
}
.stApp p,.stApp label,.stApp li {
    color:#172B4D !important;
}
.stApp h1,.stApp h2,.stApp h3,.stApp h4 {
    color:#102A43 !important;
    font-weight:750 !important;
}
[data-testid="stSidebar"],[data-testid="stSidebar"] > div {
    background:#DFE9F5 !important;
}
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 {
    color:#172B4D !important;
}
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stTextArea"] textarea {
    background:#FFFFFF !important;
    color:#172B4D !important;
    border:2px solid #7D96B2 !important;
    border-radius:8px !important;
}
[data-testid="stSelectbox"] [data-baseweb="select"] > div {
    background:#FFFFFF !important;
    border:2px solid #7D96B2 !important;
}
.stButton > button,.stDownloadButton > button,
[data-testid="stFormSubmitButton"] button {
    background:#1769D2 !important;
    color:white !important;
    border-radius:9px !important;
    min-height:44px !important;
    font-weight:750 !important;
}
.hero-banner {
    background:linear-gradient(120deg,#10264F,#1769D2);
    padding:30px;
    border-radius:18px;
    margin-bottom:22px;
}
.hero-banner h1,.hero-banner p {
    color:white !important;
}
.hero-banner h1 {
    font-size:36px !important;
    font-weight:800 !important;
}
.info-box {
    background:#DCECFB;
    border-left:5px solid #1769D2;
    padding:18px;
    border-radius:10px;
}
.info-box p,.info-box strong {
    color:#17365D !important;
}
.result-card {
    background:white;
    border:1px solid #C7D6E7;
    border-radius:12px;
    padding:18px;
    margin-bottom:14px;
}
.result-card h3,.result-card p {
    color:#172B4D !important;
}
[data-testid="stMetric"] {
    background:white;
    border:1px solid #C7D6E7;
    border-radius:12px;
    padding:16px;
}
.app-footer {
    border-top:1px solid #C7D6E7;
    margin-top:40px;
    padding-top:18px;
    color:#334E68;
    font-size:13px;
}
@media(max-width:768px) {
    .hero-banner h1 {font-size:27px !important;}
}
</style>
""", unsafe_allow_html=True)


# =========================================================
# LOCATION HELPERS
# =========================================================

def normalize_location(place):
    text = re.sub(r"\s+", " ", str(place)).strip()
    key = text.casefold().strip(" ,.")
    return CITY_ALIASES.get(key, text)


def parse_destinations(raw_text):
    """
    One destination per line is preferred.
    A single line such as 'Pune, Mumbai' is split when
    every comma-separated item is a known city/area alias.
    Full addresses containing commas remain one destination.
    """
    lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in raw_text.splitlines()
        if line.strip()
    ]

    if len(lines) == 1 and "," in lines[0]:
        pieces = [x.strip() for x in lines[0].split(",") if x.strip()]
        known = all(
            x.casefold().strip(" ,.") in CITY_ALIASES
            for x in pieces
        )
        if len(pieces) > 1 and known:
            return [normalize_location(x) for x in pieces]

    return [normalize_location(x) for x in lines]


def is_india_result(result):
    address = result.get("address", {})
    country = address.get("country", "").casefold()
    return country in ("india", "भारत")


def location_score(result, query):
    address = result.get("address", {})
    display = result.get("display_name", "").casefold()
    query_lower = query.casefold()

    score = 0

    if is_india_result(result):
        score += 100

    if "maharashtra" in display:
        score += 30

    if query_lower in display:
        score += 20

    if address.get("city") or address.get("town"):
        score += 5

    return score


@st.cache_data(ttl=86400, show_spinner=False)
def geocode_location(place):
    # Existing location logic retained.
    query = normalize_location(place)

    params = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": 5,
        "countrycodes": "in",
        "accept-language": "en"
    }

    try:
        response = requests.get(
            NOMINATIM_URL,
            params=params,
            headers=HEADERS,
            timeout=25
        )
        response.raise_for_status()
        results = response.json()

        if not results:
            return None

        results.sort(
            key=lambda item: location_score(item, query),
            reverse=True
        )

        best = results[0]

        if not is_india_result(best):
            return None

        return {
            "name": place,
            "latitude": float(best["lat"]),
            "longitude": float(best["lon"]),
            "display_name": best.get("display_name", query),
            "address": best.get("address", {})
        }

    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


# =========================================================
# DISTANCE / ROUTE
# =========================================================

def get_leg_route(start_point, end_point):
    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        f"{start_point['longitude']},{start_point['latitude']};"
        f"{end_point['longitude']},{end_point['latitude']}"
    )

    try:
        response = requests.get(
            url,
            params={
                "overview": "full",
                "geometries": "geojson",
                "steps": "true"
            },
            timeout=40
        )
        response.raise_for_status()
        data = response.json()

        if data.get("code") != "Ok" or not data.get("routes"):
            return None

        route = data["routes"][0]
        steps = []

        for leg in route.get("legs", []):
            for step in leg.get("steps", []):
                if step.get("distance", 0) <= 0:
                    continue

                maneuver = step.get("maneuver", {})
                instruction = maneuver.get("type", "Continue").replace(
                    "_", " "
                ).title()

                modifier = maneuver.get("modifier")
                road_name = step.get("name", "")

                if modifier:
                    instruction += " " + modifier

                if road_name:
                    instruction += " onto " + road_name

                steps.append({
                    "instruction": instruction,
                    "distance_km": round(step.get("distance", 0) / 1000, 2),
                    "duration_min": round(step.get("duration", 0) / 60, 1)
                })

        return {
            "distance_km": route["distance"] / 1000,
            "duration_hours": route["duration"] / 3600,
            "coordinates": route["geometry"]["coordinates"],
            "steps": steps
        }

    except (requests.RequestException, ValueError, KeyError):
        return None


def optimize_stop_order(points):
    if len(points) <= 2:
        return list(range(len(points)))

    coordinates = ";".join(
        f"{p['longitude']},{p['latitude']}" for p in points
    )

    url = f"https://router.project-osrm.org/trip/v1/driving/{coordinates}"

    try:
        response = requests.get(
            url,
            params={
                "source": "first",
                "destination": "last",
                "roundtrip": "false",
                "overview": "false"
            },
            timeout=40
        )
        response.raise_for_status()
        data = response.json()

        if data.get("code") != "Ok" or not data.get("waypoints"):
            return list(range(len(points)))

        waypoints = data["waypoints"]

        return sorted(
            range(len(waypoints)),
            key=lambda i: waypoints[i].get("waypoint_index", i)
        )

    except (requests.RequestException, ValueError, KeyError):
        return list(range(len(points)))


def get_multi_route(start, destinations, route_order="Manual"):
    places = [normalize_location(start)] + [
        normalize_location(x) for x in destinations
    ]

    points = []

    for place in places:
        point = geocode_location(place)

        if point is None:
            return {"error": f"Location not found: {place}"}

        points.append(point)

    if route_order == "Automatic" and len(points) > 2:
        order = optimize_stop_order(points)

        if len(order) == len(points):
            middle = [
                i for i in order
                if i not in (0, len(points) - 1)
            ]
            order = [0] + middle + [len(points) - 1]

            points = [points[i] for i in order]
            places = [places[i] for i in order]

    total_distance = 0
    total_duration = 0
    paths = []
    legs = []
    all_steps = []

    for i in range(len(points) - 1):
        leg = get_leg_route(points[i], points[i + 1])

        if leg is None:
            return {
                "error": (
                    f"Road route could not be calculated between "
                    f"{places[i]} and {places[i + 1]}."
                )
            }

        total_distance += leg["distance_km"]
        total_duration += leg["duration_hours"]
        paths.append(leg["coordinates"])

        legs.append({
            "from": places[i],
            "to": places[i + 1],
            "distance_km": round(leg["distance_km"], 2),
            "duration_hours": round(leg["duration_hours"], 2)
        })

        for step in leg["steps"]:
            all_steps.append({
                "leg": f"{places[i]} → {places[i + 1]}",
                **step
            })

    return {
        "places": places,
        "points": points,
        "legs": legs,
        "distance_km": round(total_distance, 2),
        "duration_hours": round(total_duration, 2),
        "paths": paths,
        "steps": all_steps
    }


# =========================================================
# ROUTE CORRIDOR POI SEARCH - IMPROVED
# =========================================================

def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)

    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return 2 * radius * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def sample_route_coordinates(paths, spacing_km=15, max_samples=30):
    """
    Sample points along the complete OSRM route geometry.
    Coordinates from GeoJSON are [longitude, latitude].
    """
    samples = []
    travelled = 0
    next_sample = 0

    for path in paths:
        if not path:
            continue

        previous = path[0]

        if not samples:
            samples.append((previous[1], previous[0]))
            next_sample = spacing_km

        for current in path[1:]:
            segment = haversine_km(
                previous[1], previous[0],
                current[1], current[0]
            )

            if segment <= 0:
                previous = current
                continue

            while travelled + segment >= next_sample:
                fraction = (next_sample - travelled) / segment
                lon = previous[0] + fraction * (current[0] - previous[0])
                lat = previous[1] + fraction * (current[1] - previous[1])
                samples.append((lat, lon))
                next_sample += spacing_km

            travelled += segment
            previous = current

    if len(samples) < max_samples:
        last_path = paths[-1] if paths else []
        if last_path:
            last = last_path[-1]
            end = (last[1], last[0])
            if end not in samples:
                samples.append(end)

    if len(samples) > max_samples:
        indexes = [
            round(i * (len(samples) - 1) / (max_samples - 1))
            for i in range(max_samples)
        ]
        samples = [samples[i] for i in indexes]

    return samples


def build_overpass_query(samples, radius=6000):
    """
    Build a smaller Overpass query for a small group of route samples.
    nwr searches nodes, ways and relations.
    """

    blocks = []

    for lat, lon in samples:
        around = f"(around:{radius},{lat},{lon})"

        blocks.extend([
            f'nwr{around}["tourism"~"hotel|guest_house|hostel|motel"];',
            f'nwr{around}["amenity"="fuel"];',
            f'nwr{around}["amenity"="atm"];',
            f'nwr{around}["tourism"~"attraction|museum|viewpoint|zoo|theme_park|gallery|picnic_site"];',
            f'nwr{around}["historic"];',
            f'nwr{around}["natural"~"peak|waterfall|beach"];',
            f'nwr{around}["leisure"="park"];'
        ])

    return (
        "[out:json][timeout:45];("
        + "".join(blocks)
        + ");out center tags;"
    )


def classify_poi(tags):
    tourism = tags.get("tourism", "")
    amenity = tags.get("amenity", "")

    if amenity == "fuel":
        return "Petrol Pumps", "⛽"

    if amenity == "atm":
        return "ATMs", "🏧"

    if tourism in ("hotel", "guest_house", "hostel", "motel"):
        return "Hotels", "🏨"

    if (
        tourism in (
            "attraction", "museum", "viewpoint", "zoo",
            "theme_park", "gallery", "picnic_site"
        )
        or tags.get("historic")
        or tags.get("natural") in ("peak", "waterfall", "beach")
        or tags.get("leisure") == "park"
    ):
        return "Tourist Attractions", "📍"

    return None, None


def extract_poi_address(tags):
    address_parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb"),
        tags.get("addr:city"),
        tags.get("addr:postcode")
    ]

    return ", ".join(
        str(part) for part in address_parts if part
    )


def get_route_pois(sample_points):
    """
    Searches the entire route corridor in batches.

    - Four route samples per Overpass request.
    - Tries a second server if the first one fails.
    - Removes duplicate OSM elements.
    - Does not cache empty results.
    - Attractions remain separate from map layers.
    """

    if not sample_points:
        st.session_state["poi_search_status"] = (
            "Route samples were not available for POI search."
        )
        return []

    batch_size = 4
    all_results = []
    seen = set()

    failed_batches = 0
    successful_batches = 0
    total_batches = math.ceil(len(sample_points) / batch_size)

    progress = st.progress(0, text="Preparing route corridor search...")

    for batch_number, start_index in enumerate(
        range(0, len(sample_points), batch_size),
        start=1
    ):
        batch = sample_points[
            start_index:start_index + batch_size
        ]

        query = build_overpass_query(batch, radius=6000)
        elements = None

        for endpoint in OVERPASS_URLS:
            try:
                response = requests.post(
                    endpoint,
                    data={"data": query},
                    headers=HEADERS,
                    timeout=60
                )

                response.raise_for_status()
                data = response.json()

                if isinstance(data, dict):
                    elements = data.get("elements", [])
                    break

            except (
                requests.RequestException,
                ValueError,
                TypeError
            ):
                continue

        if elements is None:
            failed_batches += 1
        else:
            successful_batches += 1

            for element in elements:
                tags = element.get("tags", {})

                category, emoji = classify_poi(tags)

                if not category:
                    continue

                element_key = (
                    element.get("type"),
                    element.get("id")
                )

                if element_key in seen:
                    continue

                lat = element.get("lat")
                lon = element.get("lon")

                if lat is None or lon is None:
                    center = element.get("center", {})
                    lat = center.get("lat")
                    lon = center.get("lon")

                if lat is None or lon is None:
                    continue

                seen.add(element_key)

                name = (
                    tags.get("name")
                    or tags.get("brand")
                    or tags.get("operator")
                    or category
                )

                address = extract_poi_address(tags)

                # OSM does not reliably provide live room prices.
                price = "Price Not Available"

                all_results.append({
                    "name": name,
                    "category": category,
                    "emoji": emoji,
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "address": address,
                    "price": price
                })

        progress.progress(
            batch_number / total_batches,
            text=(
                f"Searching route corridor: "
                f"{batch_number}/{total_batches} areas checked"
            )
        )

        # Small pause to reduce pressure on public Overpass servers.
        time.sleep(0.4)

    progress.empty()

    if failed_batches == total_batches:
        status = (
            "Overpass servers could not complete the search. "
            "Both available servers failed for all route batches. "
            "Please try again after some time."
        )

    elif failed_batches > 0:
        status = (
            f"Search partially completed. "
            f"{successful_batches} of {total_batches} route batches "
            f"worked; {failed_batches} batches could not be loaded. "
            f"Found {len(all_results)} places in available data."
        )

    elif not all_results:
        status = (
            "The route corridor search completed successfully, "
            "but no matching places were found in the available "
            "OpenStreetMap data. This does not mean that no places exist."
        )

    else:
        status = (
            f"Search completed successfully. "
            f"Checked {successful_batches} route batches and found "
            f"{len(all_results)} places."
        )

    st.session_state["poi_search_status"] = status

    return all_results


# =========================================================
# INTERACTIVE MAP
# =========================================================

def build_interactive_map(route, map_style, selected_layers, pois):
    center_lat = sum(
        p["latitude"] for p in route["points"]
    ) / len(route["points"])

    center_lon = sum(
        p["longitude"] for p in route["points"]
    ) / len(route["points"])

    fmap = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=6,
        tiles=None,
        control_scale=True
    )

    if map_style == "Satellite":
        folium.TileLayer(
            tiles=(
                "https://server.arcgisonline.com/ArcGIS/rest/services/"
                "World_Imagery/MapServer/tile/{z}/{y}/{x}"
            ),
            attr="Tiles © Esri",
            name="Satellite",
            overlay=False
        ).add_to(fmap)
    else:
        folium.TileLayer(
            "OpenStreetMap",
            name="Normal",
            overlay=False
        ).add_to(fmap)

    route_group = folium.FeatureGroup(
        name="Road Route",
        show=True
    )

    for path in route["paths"]:
        folium.PolyLine(
            locations=[[lat, lon] for lon, lat in path],
            color="#1769D2",
            weight=5,
            opacity=0.85
        ).add_to(route_group)

    route_group.add_to(fmap)

    stops_group = folium.FeatureGroup(
        name="Trip Stops",
        show=True
    )

    for i, point in enumerate(route["points"]):
        folium.Marker(
            [point["latitude"], point["longitude"]],
            tooltip=f"{i + 1}. {route['places'][i]}",
            popup=folium.Popup(
                f"<b>{html.escape(route['places'][i])}</b><br>"
                f"{html.escape(point.get('display_name', ''))}",
                max_width=300
            ),
            icon=folium.Icon(
                color="red" if i == 0 else "blue",
                icon="map-marker"
            )
        ).add_to(stops_group)

    stops_group.add_to(fmap)

    colors_by_category = {
        "Hotels": "purple",
        "Petrol Pumps": "orange",
        "ATMs": "green"
    }

    # Tourist attractions are intentionally excluded from the map.
    allowed_map_categories = {
        "Hotels", "Petrol Pumps", "ATMs"
    }

    for category in selected_layers:
        if category not in allowed_map_categories:
            continue

        group = folium.FeatureGroup(
            name=category,
            show=True
        )

        cluster = MarkerCluster().add_to(group)

        for poi in pois:
            if poi["category"] != category:
                continue

            popup_text = (
                f"<b>{html.escape(poi['name'])}</b><br>"
                f"{category}<br>"
                f"Price: {html.escape(poi['price'])}"
            )

            if poi.get("address"):
                popup_text += (
                    f"<br>{html.escape(poi['address'])}"
                )

            folium.Marker(
                [poi["latitude"], poi["longitude"]],
                tooltip=poi["name"],
                popup=folium.Popup(
                    popup_text,
                    max_width=280
                ),
                icon=folium.Icon(
                    color=colors_by_category[category],
                    icon="info-sign"
                )
            ).add_to(cluster)

        group.add_to(fmap)

    folium.LayerControl(collapsed=False).add_to(fmap)

    return fmap


# =========================================================
# BUDGET CALCULATOR
# =========================================================

def calculate_budget(
    travel_mode,
    distance_km,
    travellers,
    duration_days,
    fuel_price,
    mileage,
    bus_fare,
    food_per_day,
    hotel_per_night,
    hotel_rooms,
    other_expenses
):
    if travel_mode == "Own Vehicle":
        transport = (
            (distance_km * 2 / mileage) * fuel_price
            if mileage > 0 else 0
        )
    else:
        transport = bus_fare * travellers

    food = food_per_day * travellers * duration_days
    hotel_nights = max(duration_days - 1, 0)
    hotel = hotel_per_night * hotel_rooms * hotel_nights

    total = transport + food + hotel + other_expenses

    return {
        "transport": round(transport, 2),
        "food": round(food, 2),
        "hotel": round(hotel, 2),
        "other": round(other_expenses, 2),
        "total": round(total, 2),
        "per_person": round(total / max(travellers, 1), 2)
    }


# =========================================================
# GROQ AI ITINERARY
# =========================================================

def generate_itinerary(
    start,
    destinations,
    travel_mode,
    travel_date,
    duration_days,
    travellers,
    budget,
    route
):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        return (
            "AI itinerary is unavailable because GROQ_API_KEY was not "
            "found in your .env file. Route and budget calculations "
            "can still work."
        )

    if route and route.get("legs"):
        actual_order = route["places"]

        legs_text = "\n".join(
            f"{leg['from']} to {leg['to']}: {leg['distance_km']} km"
            for leg in route["legs"]
        )

        total_distance = route["distance_km"]

    else:
        actual_order = [start] + destinations
        legs_text = "Road route data unavailable."
        total_distance = "Unavailable"

    prompt = f"""
You are a practical travel planning assistant.

ACTUAL ROUTE ORDER:
{" -> ".join(actual_order)}

Travel mode: {travel_mode}
Travel date: {travel_date}
Trip duration: {duration_days} days
Number of travellers: {travellers}
Estimated group budget: Rs. {budget:,.2f}

ACTUAL OSRM ROAD ROUTE DATA:
{legs_text}

Total road distance from the route engine: {total_distance} km

STRICT ACCURACY RULES:
1. Follow the actual route order exactly.
2. Do not change or invent the road distances.
3. Do not calculate a different distance.
4. Do not invent petrol prices, mileage or fuel expenses.
5. Do not claim live hotel prices or hotel availability.
6. Do not invent exact ticket prices.
7. Do not claim that a place is open now.
8. If information is uncertain, clearly say verify before travel.
9. Divide the trip into {duration_days} days.
10. Include practical sightseeing, meal and rest suggestions.
11. Use simple English, headings and bullet points.
12. Do not present estimated suggestions as confirmed bookings.

Create a useful day-by-day travel itinerary.
"""

    try:
        client = Groq(api_key=api_key)

        models = [
            "openai/gpt-oss-20b",
            "openai/gpt-oss-120b"
        ]

        for model in models:
            try:
                result = client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are an accurate travel planner. "
                                "Never fabricate route distances, prices "
                                "or bookings."
                            )
                        },
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.4,
                    max_tokens=2200
                )

                return result.choices[0].message.content

            except Exception:
                continue

        return (
            "Groq AI service is unavailable. "
            "Check your API key and internet."
        )

    except Exception:
        return (
            "AI itinerary could not be generated. "
            "Check your Groq API configuration."
        )


# =========================================================
# PDF REPORT
# =========================================================

def create_pdf(
    start,
    destinations,
    travel_mode,
    travel_date,
    duration_days,
    travellers,
    route,
    budget,
    itinerary
):
    buffer = io.BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=38,
        leftMargin=38,
        topMargin=38,
        bottomMargin=38
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "TravelTitle",
        parent=styles["Title"],
        textColor=colors.HexColor("#102A56"),
        alignment=TA_CENTER,
        fontSize=21,
        leading=27
    )

    heading_style = ParagraphStyle(
        "TravelHeading",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#1769D2"),
        fontSize=13,
        leading=18,
        spaceBefore=12,
        spaceAfter=8
    )

    body_style = ParagraphStyle(
        "TravelBody",
        parent=styles["BodyText"],
        textColor=colors.HexColor("#172B4D"),
        fontSize=9,
        leading=14,
        spaceAfter=6
    )

    story = [
        Paragraph("AI Smart Travel Planner", title_style),
        Spacer(1, 12),
        Paragraph("Trip Summary", heading_style)
    ]

    actual_places = (
        route["places"] if route and route.get("places")
        else [start] + destinations
    )

    summary = [
        ["Route", " → ".join(actual_places)],
        ["Travel Mode", travel_mode],
        ["Travel Date", str(travel_date)],
        ["Duration", f"{duration_days} days"],
        ["Travellers", str(travellers)]
    ]

    if route and route.get("distance_km") is not None:
        summary.append([
            "Total Road Distance",
            f"{route['distance_km']:,.2f} km"
        ])

    summary_table = Table(
        summary,
        colWidths=[140, 355]
    )

    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#DCE8F6")),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#172B4D")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C5D4E6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))

    story.extend([
        summary_table,
        Spacer(1, 12),
        Paragraph("Route Details", heading_style)
    ])

    if route and route.get("legs"):
        for leg in route["legs"]:
            story.append(Paragraph(
                f"{html.escape(leg['from'])} to "
                f"{html.escape(leg['to'])}: "
                f"{leg['distance_km']:,.2f} km; "
                f"estimated driving time "
                f"{leg['duration_hours']:.1f} hours",
                body_style
            ))
    else:
        story.append(
            Paragraph("Route details unavailable.", body_style)
        )

    story.append(
        Paragraph("Estimated Budget", heading_style)
    )

    budget_rows = [
        ["Expense", "Estimated Cost (Rs.)"],
        ["Transport", f"{budget['transport']:,.2f}"],
        ["Food", f"{budget['food']:,.2f}"],
        ["Hotel", f"{budget['hotel']:,.2f}"],
        ["Other Expenses", f"{budget['other']:,.2f}"],
        ["Total", f"{budget['total']:,.2f}"],
        ["Per Person", f"{budget['per_person']:,.2f}"]
    ]

    budget_table = Table(
        budget_rows,
        colWidths=[245, 250]
    )

    budget_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1769D2")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#172B4D")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C5D4E6")),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))

    story.extend([
        budget_table,
        Spacer(1, 12),
        Paragraph("AI Travel Itinerary", heading_style)
    ])

    safe_itinerary = html.escape(itinerary).replace(
        "\n", "<br/>"
    )

    story.append(
        Paragraph(safe_itinerary, body_style)
    )

    story.append(Spacer(1, 12))

    story.append(Paragraph(
        "Disclaimer: Route, cost and AI recommendations are estimates. "
        "Verify current fares, accommodation prices, opening hours and "
        "travel conditions before departure.",
        body_style
    ))

    document.build(story)
    buffer.seek(0)

    return buffer.getvalue()


# =========================================================
# HEADER
# =========================================================

st.markdown("""
<div class="hero-banner">
    <h1>✈️ AI Smart Travel Planner</h1>
    <p>
        Plan multi-city journeys, explore complete road corridors,
        estimate expenses and generate an AI travel itinerary.
    </p>
</div>
""", unsafe_allow_html=True)


# =========================================================
# SIDEBAR FORM
# =========================================================

st.sidebar.title("Trip Details")
st.sidebar.write("Enter your journey information below.")

with st.sidebar.form("travel_form"):

    starting_location = st.text_input(
        "Starting Location",
        placeholder="e.g. Solapur"
    )

    destinations_input = st.text_area(
        "Destinations",
        placeholder=(
            "Pune\n"
            "Hadapsar, Pune\n"
            "Dadar, Mumbai"
        ),
        height=120,
        help=(
            "Enter one destination per line. You can also enter "
            "'Pune, Mumbai' on one line. Full addresses can contain commas."
        )
    )

    route_order = st.selectbox(
        "Route Order",
        ["Manual", "Automatic"],
        help=(
            "Manual follows your entered order. Automatic approximately "
            "optimizes intermediate stops while keeping the start and end."
        )
    )

    travel_mode = st.selectbox(
        "Travel Mode",
        ["Own Vehicle", "Bus", "Other Public Transport"]
    )

    travel_date = st.date_input("Travel Date")

    duration_days = st.number_input(
        "Trip Duration (Days)",
        min_value=1,
        max_value=60,
        value=3
    )

    travellers = st.number_input(
        "Number of Travellers",
        min_value=1,
        max_value=100,
        value=2
    )

    st.markdown("---")
    st.subheader("Transport Expenses")

    fuel_price = st.number_input(
        "Fuel Price per Litre (Rs.)",
        min_value=0.0,
        value=105.0,
        step=1.0
    )

    mileage = st.number_input(
        "Vehicle Mileage (km/litre)",
        min_value=1.0,
        value=40.0,
        step=1.0
    )

    bus_fare = st.number_input(
        "Bus Fare per Person (Rs.) - Entire Trip",
        min_value=0.0,
        value=500.0,
        step=50.0
    )

    st.markdown("---")
    st.subheader("Budget Settings")

    food_per_day = st.number_input(
        "Food per Person per Day (Rs.)",
        min_value=0.0,
        value=300.0,
        step=50.0
    )

    hotel_per_night = st.number_input(
        "Hotel per Room per Night (Rs.)",
        min_value=0.0,
        value=1500.0,
        step=100.0
    )

    hotel_rooms = st.number_input(
        "Number of Hotel Rooms",
        min_value=0,
        max_value=50,
        value=1
    )

    other_expenses = st.number_input(
        "Other Expenses for Entire Trip (Rs.)",
        min_value=0.0,
        value=500.0,
        step=100.0
    )

    submitted = st.form_submit_button(
        "Plan My Trip",
        use_container_width=True
    )


# =========================================================
# HOME SCREEN
# =========================================================

if not submitted:
    st.markdown("""
    <div class="info-box">
        <p>
        <strong>Ready for your next adventure?</strong><br>
        Enter your starting location and destinations.
        Select Manual or Automatic route order and click Plan My Trip.
        </p>
    </div>
    """, unsafe_allow_html=True)

    st.subheader("What You Can Do")

    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown("""
        <div class="result-card">
            <h3>🗺️ Multi-City Route</h3>
            <p>Area-level locations, route optimization, corridor places and directions.</p>
        </div>
        """, unsafe_allow_html=True)

    with c2:
        st.markdown("""
        <div class="result-card">
            <h3>💰 Budget Planner</h3>
            <p>Estimate transport, food, hotel and other expenses.</p>
        </div>
        """, unsafe_allow_html=True)

    with c3:
        st.markdown("""
        <div class="result-card">
            <h3>🤖 AI Itinerary</h3>
            <p>Generate a day-by-day plan for your multi-city trip.</p>
        </div>
        """, unsafe_allow_html=True)


# =========================================================
# PROCESS TRIP
# =========================================================

if submitted:

    destinations = parse_destinations(destinations_input)

    if not starting_location.strip():
        st.error("Please enter your Starting Location.")

    elif not destinations:
        st.error("Please enter at least one destination.")

    else:
        all_places = [starting_location.strip()] + destinations

        if any(
            normalize_location(all_places[i]).casefold()
            == normalize_location(all_places[i + 1]).casefold()
            for i in range(len(all_places) - 1)
        ):
            st.error(
                "Two consecutive locations are the same. Please check your route."
            )

        else:
            with st.spinner(
                "Finding locations and calculating road routes..."
            ):
                route = get_multi_route(
                    starting_location.strip(),
                    destinations,
                    route_order
                )

            st.subheader("🗺️ Your Multi-City Route")

            if route.get("error"):
                st.error(route["error"])

                st.info(
                    "Try a more specific location, for example "
                    "'Hadapsar, Pune, Maharashtra' or 'Dadar, Mumbai'."
                )

            else:
                st.markdown(
                    '<div class="info-box"><p><strong>Travel Order</strong><br>'
                    + html.escape(" → ".join(route["places"]))
                    + '</p></div>',
                    unsafe_allow_html=True
                )

                c1, c2 = st.columns(2)

                c1.metric(
                    "Total Road Distance",
                    f"{route['distance_km']:,.2f} km"
                )

                c2.metric(
                    "Estimated Driving Time",
                    f"{route['duration_hours']:.1f} hours"
                )

                st.caption(
                    "Driving time excludes sightseeing, meal breaks, "
                    "traffic delays and overnight stops."
                )

                st.markdown("#### Route by City")

                legs_df = pd.DataFrame(
                    route["legs"]
                ).rename(
                    columns={
                        "from": "Starting Location",
                        "to": "Next Location",
                        "distance_km": "Distance (km)",
                        "duration_hours": "Driving Time (hours)"
                    }
                )

                st.dataframe(
                    legs_df,
                    use_container_width=True,
                    hide_index=True
                )

                # =========================================
                # MAP
                # =========================================

                st.markdown("#### Explore the Route Map")

                map_style = st.radio(
                    "Map View",
                    ["Normal", "Satellite"],
                    horizontal=True,
                    key="map_style"
                )

                selected_layers = st.multiselect(
                    "Show on map",
                    ["Hotels", "Petrol Pumps", "ATMs"],
                    default=["Hotels", "Petrol Pumps", "ATMs"],
                    key="poi_layers"
                )

                route_samples = sample_route_coordinates(
                    route["paths"],
                    spacing_km=15,
                    max_samples=30
                )

                with st.spinner(
                    "Searching Hotels, Petrol Pumps, ATMs and Tourist Attractions along the complete route..."
                ):
                    pois = get_route_pois(
                        tuple(route_samples)
                    )

                hotels = [
                    p for p in pois
                    if p["category"] == "Hotels"
                ]

                pumps = [
                    p for p in pois
                    if p["category"] == "Petrol Pumps"
                ]

                atms = [
                    p for p in pois
                    if p["category"] == "ATMs"
                ]

                attractions = [
                    p for p in pois
                    if p["category"] == "Tourist Attractions"
                ]

                st.caption(
                    f"Found {len(hotels)} hotels, "
                    f"{len(pumps)} petrol pumps, "
                    f"{len(atms)} ATMs and "
                    f"{len(attractions)} tourist attractions "
                    "in available OpenStreetMap data."
                )

                if pois:
                    st.success(
                        st.session_state.get(
                            "poi_search_status",
                            "POI search completed."
                        )
                    )
                else:
                    st.warning(
                        st.session_state.get(
                            "poi_search_status",
                            "No places were returned."
                        )
                    )

                interactive_map = build_interactive_map(
                    route,
                    map_style,
                    selected_layers,
                    pois
                )

                st_folium(
                    interactive_map,
                    use_container_width=True,
                    height=580,
                    returned_objects=[]
                )

                st.caption(
                    "Map places and road routes use OpenStreetMap/OSRM data. "
                    "Satellite imagery is provided by Esri and is not necessarily live."
                )

                # =========================================
                # TOURIST ATTRACTIONS - SEPARATE SECTION
                # =========================================

                st.subheader(
                    "📍 Tourist Attractions Along Your Route"
                )

                st.caption(
                    "These attractions are shown separately and are not displayed on the map."
                )

                if attractions:
                    attraction_df = pd.DataFrame([
                        {
                            "Attraction": p["name"],
                            "Address": p["address"] or "Address Not Available",
                            "Category": p["category"]
                        }
                        for p in attractions
                    ])

                    st.dataframe(
                        attraction_df,
                        use_container_width=True,
                        hide_index=True
                    )

                else:
                    st.info(
                        "No tourist attractions were returned for this route corridor. "
                        "This does not mean there are no attractions; OpenStreetMap "
                        "coverage may be incomplete."
                    )

                # =========================================
                # HOTEL LIST
                # =========================================

                st.subheader("🏨 Hotels Along Your Route")

                if hotels:
                    hotel_df = pd.DataFrame([
                        {
                            "Hotel": p["name"],
                            "Address": p["address"] or "Address Not Available",
                            "Room Price": p["price"]
                        }
                        for p in hotels
                    ])

                    st.dataframe(
                        hotel_df,
                        use_container_width=True,
                        hide_index=True
                    )

                else:
                    st.info(
                        "No hotels were returned in the available route-corridor data."
                    )

                # =========================================
                # PETROL PUMPS
                # =========================================

                st.subheader("⛽ Petrol Pumps Along Your Route")

                if pumps:
                    pump_df = pd.DataFrame([
                        {
                            "Petrol Pump": p["name"],
                            "Address": p["address"] or "Address Not Available"
                        }
                        for p in pumps
                    ])

                    st.dataframe(
                        pump_df,
                        use_container_width=True,
                        hide_index=True
                    )

                else:
                    st.info(
                        "No petrol pumps were returned in the available route-corridor data."
                    )

                # =========================================
                # ATMS
                # =========================================

                st.subheader("🏧 ATMs Along Your Route")

                if atms:
                    atm_df = pd.DataFrame([
                        {
                            "ATM": p["name"],
                            "Address": p["address"] or "Address Not Available"
                        }
                        for p in atms
                    ])

                    st.dataframe(
                        atm_df,
                        use_container_width=True,
                        hide_index=True
                    )

                else:
                    st.info(
                        "No ATMs were returned in the available route-corridor data."
                    )

                # =========================================
                # TURN-BY-TURN DIRECTIONS
                # =========================================

                with st.expander(
                    "🧭 Turn-by-turn Directions",
                    expanded=True
                ):
                    if route["steps"]:
                        current_leg = None
                        counter = 0

                        for step in route["steps"]:
                            if step["leg"] != current_leg:
                                current_leg = step["leg"]
                                st.markdown(f"**{current_leg}**")
                                counter = 0

                            counter += 1

                            st.write(
                                f"{counter}. **{step['instruction']}** — "
                                f"{step['distance_km']:.2f} km, "
                                f"{step['duration_min']:.0f} min"
                            )

                    else:
                        st.info(
                            "Detailed turn-by-turn directions are unavailable."
                        )

            # =============================================
            # BUDGET
            # =============================================

            st.subheader("💰 Estimated Travel Budget")

            distance_for_budget = (
                route["distance_km"]
                if not route.get("error")
                else 0
            )

            budget = calculate_budget(
                travel_mode=travel_mode,
                distance_km=distance_for_budget,
                travellers=int(travellers),
                duration_days=int(duration_days),
                fuel_price=float(fuel_price),
                mileage=float(mileage),
                bus_fare=float(bus_fare),
                food_per_day=float(food_per_day),
                hotel_per_night=float(hotel_per_night),
                hotel_rooms=int(hotel_rooms),
                other_expenses=float(other_expenses)
            )

            c1, c2 = st.columns(2)

            c1.metric(
                "Total Group Budget",
                f"₹{budget['total']:,.2f}"
            )

            c2.metric(
                "Estimated Cost Per Person",
                f"₹{budget['per_person']:,.2f}"
            )

            budget_df = pd.DataFrame({
                "Expense Category": [
                    "Transport",
                    "Food",
                    "Hotel",
                    "Other Expenses",
                    "Total"
                ],
                "Estimated Cost (Rs.)": [
                    budget["transport"],
                    budget["food"],
                    budget["hotel"],
                    budget["other"],
                    budget["total"]
                ]
            })

            st.dataframe(
                budget_df,
                use_container_width=True,
                hide_index=True
            )

            chart_df = pd.DataFrame({
                "Expense": [
                    "Transport",
                    "Food",
                    "Hotel",
                    "Other Expenses"
                ],
                "Cost (Rs.)": [
                    budget["transport"],
                    budget["food"],
                    budget["hotel"],
                    budget["other"]
                ]
            }).set_index("Expense")

            st.bar_chart(chart_df)

            if travel_mode == "Own Vehicle":
                st.info(
                    "Fuel cost assumes a return journey over the complete "
                    "multi-city route. It uses the mileage and fuel price "
                    "entered in the sidebar."
                )

            # =============================================
            # AI ITINERARY
            # =============================================

            st.subheader("🤖 Your AI Travel Itinerary")

            with st.spinner(
                "Generating your travel itinerary..."
            ):
                itinerary = generate_itinerary(
                    start=starting_location.strip(),
                    destinations=destinations,
                    travel_mode=travel_mode,
                    travel_date=travel_date,
                    duration_days=int(duration_days),
                    travellers=int(travellers),
                    budget=budget["total"],
                    route=route if not route.get("error") else None
                )

            st.markdown(itinerary)

            # =============================================
            # PDF EXPORT
            # =============================================

            st.subheader("📄 Download Your Travel Report")

            try:
                pdf_data = create_pdf(
                    start=starting_location.strip(),
                    destinations=destinations,
                    travel_mode=travel_mode,
                    travel_date=travel_date,
                    duration_days=int(duration_days),
                    travellers=int(travellers),
                    route=route if not route.get("error") else None,
                    budget=budget,
                    itinerary=itinerary
                )

                st.download_button(
                    label="Download Travel Plan (PDF)",
                    data=pdf_data,
                    file_name="AI_Smart_Travel_Plan.pdf",
                    mime="application/pdf",
                    use_container_width=True
                )

            except Exception as error:
                st.error(
                    f"PDF generation failed: {error}"
                )


# =========================================================
# FOOTER
# =========================================================

st.markdown("""
<div class="app-footer">
    <p>
        <strong>AI Smart Travel Planner</strong><br>
        Built with Python, Streamlit, OpenStreetMap, OSRM and Groq AI.
    </p>
    <p>
        Distances, travel times, budgets and AI recommendations are estimates.
        OpenStreetMap place coverage may be incomplete. Verify current fares,
        hotel prices, opening hours and travel conditions before departure.
    </p>
</div>
""", unsafe_allow_html=True)
