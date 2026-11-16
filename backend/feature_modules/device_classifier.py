"""
device_classifier.py
Hybrid device fingerprinting using IEEE LAA randomized-MAC detection,
MAC OUI vendor prefixes, hostname/NetBIOS keywords, and user overrides.
"""

# Curated consumer MAC OUI prefixes (first 3 octets, lowercase colon-separated)
OUI_CATEGORIES = {
    # Phones & Tablets ("mobile")
    "00:1a:11": ("Google", "mobile"), "3c:5a:b4": ("Google", "mobile"),
    "f4:f5:d8": ("Google", "mobile"), "ac:37:43": ("HTC", "mobile"),
    "00:17:f2": ("Apple", "mobile"), "28:cf:e9": ("Apple", "mobile"),
    "3c:15:c2": ("Apple", "mobile"), "a4:83:e7": ("Apple", "mobile"),
    "f0:18:98": ("Apple", "mobile"), "dc:a9:04": ("Apple", "mobile"),
    "00:12:fb": ("Samsung", "mobile"), "24:4b:81": ("Samsung", "mobile"),
    "5c:0a:5b": ("Samsung", "mobile"), "8c:77:12": ("Samsung", "mobile"),
    "cc:07:ab": ("Samsung", "mobile"), "34:80:b3": ("Xiaomi", "mobile"),
    "64:cc:2e": ("Xiaomi", "mobile"), "78:11:dc": ("Xiaomi", "mobile"),
    "98:fa:e3": ("Xiaomi", "mobile"), "f8:a4:5f": ("Xiaomi", "mobile"),
    "2c:59:8a": ("Vivo", "mobile"), "50:3e:aa": ("Vivo", "mobile"),
    "a4:50:46": ("Xiaomi", "mobile"), "e4:46:da": ("Xiaomi", "mobile"),
    "18:f0:e4": ("Xiaomi", "mobile"), "c4:0b:cb": ("Xiaomi", "mobile"),
    "1c:77:f6": ("Oppo", "mobile"), "8c:0e:e3": ("Oppo", "mobile"),
    "1c:8b:ef": ("Xiaomi", "mobile"),
    "00:e0:fc": ("Huawei", "mobile"), "48:46:fb": ("Huawei", "mobile"),

    # Laptops & Workstations ("laptop")
    "00:1b:21": ("Intel", "laptop"), "34:13:e8": ("Intel", "laptop"),
    "48:51:b7": ("Intel", "laptop"), "60:67:20": ("Intel", "laptop"),
    "80:86:f2": ("Intel", "laptop"), "a4:c4:94": ("Intel", "laptop"),
    "d4:3d:7e": ("Intel", "laptop"), "e8:b1:fc": ("Intel", "laptop"),
    "00:14:22": ("Dell", "laptop"), "18:03:73": ("Dell", "laptop"),
    "b0:83:fe": ("Dell", "laptop"), "f8:b1:56": ("Dell", "laptop"),
    "00:21:cc": ("Lenovo", "laptop"), "28:d2:44": ("Lenovo", "laptop"),
    "54:ee:75": ("Lenovo", "laptop"), "98:fa:9b": ("Lenovo", "laptop"),
    "c8:5b:76": ("Lenovo", "laptop"), "e8:6a:64": ("Lenovo", "laptop"),
    "04:d9:f5": ("ASUS", "laptop"), "2c:fd:a1": ("ASUS", "laptop"),
    "ac:22:0b": ("ASUS", "laptop"), "00:26:55": ("HP", "laptop"),
    "3c:d9:2b": ("HP", "laptop"), "94:57:a5": ("HP", "laptop"),
    "00:50:56": ("VMware", "laptop"), "08:00:27": ("VirtualBox", "laptop"),

    # IoT & Smart Appliances ("iot")
    "18:fe:34": ("Espressif IoT", "iot"), "24:0a:c4": ("Espressif IoT", "iot"),
    "30:ae:a4": ("Espressif IoT", "iot"), "84:cc:a8": ("Espressif IoT", "iot"),
    "ac:67:b2": ("Espressif IoT", "iot"), "dc:4f:22": ("Espressif IoT", "iot"),
    "10:d5:61": ("Tuya Smart", "iot"), "50:8a:06": ("Tuya Smart", "iot"),
    "d8:f1:5b": ("Tuya Smart", "iot"), "00:17:88": ("Philips Hue", "iot"),
    "b8:27:eb": ("Raspberry Pi", "iot"), "dc:a6:32": ("Raspberry Pi", "iot"),
    "e4:5f:01": ("Raspberry Pi", "iot"), "44:65:0d": ("Amazon Echo", "iot"),
    "68:37:e9": ("Amazon Echo", "iot"), "f0:f0:a4": ("Amazon Smart", "iot"),
    "00:0e:58": ("Sonos", "iot"), "78:28:ca": ("Sonos", "iot"),
    "b0:a7:37": ("Roku", "iot"), "d8:31:34": ("Roku", "iot"),
    "50:c7:bf": ("TP-Link Smart", "iot"), "b0:be:76": ("TP-Link", "iot"),

    # Other Devices: Printers, Game Consoles, Media ("other")
    "00:04:1f": ("PlayStation", "other"), "28:0d:fc": ("PlayStation", "other"),
    "70:9e:29": ("PlayStation", "other"), "f8:46:1c": ("PlayStation", "other"),
    "00:09:bf": ("Nintendo", "other"), "34:af:2c": ("Nintendo", "other"),
    "58:bd:a3": ("Nintendo", "other"), "98:b6:e9": ("Nintendo", "other"),
    "00:50:f2": ("Xbox", "other"), "7c:ed:8d": ("Xbox", "other"),
    "00:00:48": ("Epson Printer", "other"), "00:26:ab": ("Epson Printer", "other"),
    "00:1e:8f": ("Canon Printer", "other"), "18:0c:ac": ("Canon Printer", "other"),
    "00:1b:a9": ("Brother Printer", "other"), "30:05:5c": ("Brother Printer", "other"),
}

KEYWORD_RULES = [
    ("laptop", ["thinkpad", "macbook", "laptop", "desktop", "workstation", "pc", "ubuntu", "fedora", "dell", "lenovo", "asus", "acer", "msi", "surface", "hp", "matebook", "rog"]),
    ("mobile", ["iphone", "ipad", "android", "redmi", "xiaomi", "poco", "vivo", "oppo", "realme", "infinix", "tecno", "itel", "galaxy", "samsung", "pixel", "oneplus", "huawei", "honor", "nokia", "moto", "phone", "tab"]),
    ("iot", ["esp", "tuya", "smart-tv", "smarttv", "smart-plug", "smart-bulb", "bulb", "plug", "cam", "sensor", "echo", "alexa", "nest", "hue", "sonos", "roku", "bravia", "webos", "tizen", "tv", "raspberry", "arduino", "tapo"]),
    ("other", ["printer", "canon", "epson", "brother", "laserjet", "deskjet", "ps4", "ps5", "playstation", "xbox", "nintendo", "switch", "console"]),
]


def is_randomized_mac(mac_address: str) -> bool:
    """
    Checks the IEEE 802 Locally Administered Address (LAA) bit.
    If the 2nd hex char of the first octet is 2, 6, A, or E, the MAC is randomized.
    """
    if not mac_address or len(mac_address) < 2:
        return False
    second_char = mac_address.strip().lower()[1]
    return second_char in {"2", "6", "a", "e"}


def classify_device(mac_address: str, hostname: str = "Unknown", custom_name: str = None, override_type: str = None) -> dict:
    """
    Returns device classification metadata:
      - device_type: 'mobile' | 'laptop' | 'iot' | 'other' | 'randomized'
      - vendor: Resolved hardware vendor or 'Private / Randomized MAC'
      - is_randomized: bool
    """
    mac_clean = (mac_address or "").lower().replace("-", ":")
    randomized = is_randomized_mac(mac_clean)
    oui = mac_clean[:8]

    vendor = "Private / Randomized MAC" if randomized else "Unknown Vendor"
    oui_type = None
    if not randomized and oui in OUI_CATEGORIES:
        vendor, oui_type = OUI_CATEGORIES[oui]

    # 1. Explicit user category override
    if override_type and override_type in {"mobile", "laptop", "iot", "other", "randomized"}:
        return {"device_type": override_type, "vendor": vendor, "is_randomized": randomized}

    # 2. Keyword match against user's custom alias first, then resolved hostname
    search_pool = " ".join(filter(None, [custom_name, hostname])).lower()
    if search_pool and search_pool != "unknown":
        for category, keywords in KEYWORD_RULES:
            if any(kw in search_pool for kw in keywords):
                return {"device_type": category, "vendor": vendor, "is_randomized": randomized}

    # 3. Factory OUI match
    if oui_type:
        return {"device_type": oui_type, "vendor": vendor, "is_randomized": randomized}

    # 4. Unresolved Randomized MAC fallback -> Pyramid Prism indicator
    if randomized:
        return {"device_type": "randomized", "vendor": vendor, "is_randomized": True}

    # 5. Default fallback -> Mobile / Standard Blue
    return {"device_type": "mobile", "vendor": vendor, "is_randomized": False}