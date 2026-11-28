"""
HyperOS-wcreator - sources de données des cadrans officiels Xiaomi.

Le premier mot (u32) de chaque élément de données vaut :
    bits 0-15  : code de la source (tableau ci-dessous)
    bits 16-23 : paramètre (nombre de chiffres pour un nombre…)
    bits 24-31 : type d'élément (0x1_ nombre, 0x20 liste de valeurs,
                 0x30 aiguille, 0x40 arc, 0x50 barre, 0x00 texte)
Table établie en alignant les manifest.xml et resource.bin de 7 cadrans.
"""

# code : (nom dans le manifest, libellé français, valeur de démonstration)
SOURCES = {
    0x1108: ("timeHour", "Heure", 10),
    0x1110: ("timeMinute", "Minute", 8),
    0x1118: ("timeSecond", "Seconde", 36),
    0x1210: ("dateMonth", "Mois", 11),
    0x1218: ("dateDay", "Jour du mois", 27),
    0x1220: ("dateWeek", "Jour de la semaine", 5),
    0x1238: ("dateLunarDay", "Jour lunaire (phase de lune)", 14),
    0x2108: ("healthStepCount", "Nombre de pas", 8542),
    0x2110: ("healthStepProgress", "Objectif de pas (%)", 70),
    0x2208: ("healthHeartRate", "Fréquence cardiaque", 72),
    0x2308: ("healthCalorieValue", "Calories", 320),
    0x2310: ("healthCalorieProgress", "Objectif de calories (%)", 45),
    0x3120: ("weatherCurrentTemperature", "Température (°C)", 12),
    0x3128: ("weatherCurrentHumidity", "Humidité (%)", 65),
    0x3130: ("weatherCurrentWeather", "Météo (icône)", 1),
    0x3148: ("weatherCurrentWindLevel", "Force du vent", 3),
    0x31A8: ("weatherCurrentWindDirection", "Direction du vent", 2),
    0x31D0: ("weatherCurrentTemperatureFahrenheit", "Température (°F)", 54),
    0x3218: ("weatherTodayTemperatureMax", "Température max (°C)", 15),
    0x3220: ("weatherTodayTemperatureMin", "Température min (°C)", 6),
    0x3268: ("weatherTodayTemperatureMaxFahrenheit", "Température max (°F)", 59),
    0x3270: ("weatherTodayTemperatureMinFahrenheit", "Température min (°F)", 43),
    0x4108: ("systemStatusBattery", "Batterie (%)", 85),
    0x4208: ("systemSensorFusionAltitude", "Altitude (m)", 245),
    0x4250: ("systemSensorCompass", "Boussole (°)", 30),
}

BY_NAME = {v[0]: k for k, v in SOURCES.items()}


def demo_value(code, fine=False):
    """Valeur d'exemple. `fine` : l'heure et la minute tiennent compte des minutes/secondes."""
    name, _, value = SOURCES.get(code, ("", "", 0))
    if fine:
        if code == 0x1108:
            return 10 + 8 / 60
        if code == 0x1110:
            return 8 + 36 / 60
    return value


def label(code):
    return SOURCES.get(code, (None, f"Source {code:#06x}", 0))[1]
