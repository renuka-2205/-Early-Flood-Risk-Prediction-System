"""Actions suggested for each risk level."""

GUIDANCE = {
    "Low": {
        "headline": "No flood warning. Keep normal monitoring.",
        "authorities": [
            "Continue daily checks of rainfall and river readings.",
            "Keep drains and sluice gates clear.",
            "Review the stock list for relief supplies.",
        ],
        "community": [
            "Keep important documents in a waterproof bag.",
            "Know the nearest raised shelter and the route to it.",
            "Keep drains around your home free of waste.",
        ],
    },
    "Medium": {
        "headline": "Conditions favour flooding. Get ready.",
        "authorities": [
            "Check river and rainfall readings several times a day.",
            "Put rescue teams and boats on standby.",
            "Prepare relief camps, drinking water, food and medicines.",
            "Inspect embankments and pumping stations in low-lying wards.",
        ],
        "community": [
            "Charge phones and keep a torch and radio ready.",
            "Move valuables, grain and seed to a higher place.",
            "Store drinking water and essential medicines.",
            "Avoid river banks and flooded roads.",
        ],
    },
    "High": {
        "headline": "Flood likely within the next three days. Act now.",
        "authorities": [
            "Start evacuating low-lying and riverside areas.",
            "Open relief camps and send supplies to them.",
            "Deploy rescue teams and boats to vulnerable wards.",
            "Issue public warnings and keep control rooms staffed day and night.",
            "Move livestock to raised ground and protect stored grain.",
        ],
        "community": [
            "Move to a shelter or higher ground when told to, or sooner if water rises.",
            "Help children, older people and people with disabilities first.",
            "Switch off electricity at the mains before leaving.",
            "Do not walk or drive through moving water.",
            "Take documents, medicines, water and a torch.",
        ],
    },
}


def recommend(level, landslide_index=0):
    guidance = GUIDANCE[level]
    result = {
        "headline": guidance["headline"],
        "authorities": list(guidance["authorities"]),
        "community": list(guidance["community"]),
    }
    if landslide_index >= 1:
        result["authorities"].append("Watch hill slopes and be ready to close roads below them.")
        result["community"].append(
            "On or below hills, leave if you see cracks, tilting trees or muddy springs.")
    return result
