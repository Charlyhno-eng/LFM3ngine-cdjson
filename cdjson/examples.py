"""Prompts and schemas for the playground's built-in examples."""

import json

from .engine import DEFAULT_MAX_TOKENS, MAX_TOKENS


def array(items, **bounds):
    return {"type": "array", "items": schema(items), **bounds}


def schema(value):
    return {"type": value} if isinstance(value, str) else value


def record(**fields):
    return {
        "type": "object",
        "properties": {name: schema(value) for name, value in fields.items()},
        "required": list(fields),
        "additionalProperties": False,
    }


def example(title, size, prompt, output_schema=None, *, max_tokens=DEFAULT_MAX_TOKENS):
    return {
        "title": title,
        "size": size,
        "prompt": prompt,
        "schema": json.dumps(output_schema, indent=2) if output_schema is not None else "",
        "max_tokens": max_tokens,
    }


def fixture(title, value):
    return example(
        title, "Large", f"Return the complete {title.lower()} specified by the schema.",
        {"const": value}, max_tokens=MAX_TOKENS,
    )


EXAMPLES = [
    example(
        "Person and city", "Small",
        'Extract the first name and city from this sentence: "Camille lives in Nantes."',
        record(first_name="string", city="string"),
    ),
    example("Boolean decision", "Small", "Is 17 a prime number?", schema("boolean")),
    example("Ticket priority", "Small", "Classify a complete production outage by priority.",
            {"enum": ["low", "medium", "high", "critical"]}),
    example("Exact response", "Small", "Return the exact service status defined by the schema.",
            {"const": {"status": "online", "version": 1}}),
    example("Color palette", "Small", "Return an array of three distinct hex colors for a night sky.",
            array("string")),
    example("Unit conversion", "Small", "Convert 2.5 kilometers to meters.",
            record(input_km="number", output_m="number")),
    example(
        "Free-form JSON", "Small",
        "Convert these notes to JSON: the event is a picnic with 6 guests and an outdoor location. "
        "Include event, guests, and outdoors.",
    ),
    example(
        "Contact card", "Small",
        "Extract a contact card for Jordan Lee, who works at Northstar Studio and uses jordan@example.com.",
        record(name="string", company="string", email="string"),
    ),
    example(
        "Weather forecast", "Medium",
        "Create a fictional three-day forecast for Seattle. Use Celsius and integer rain percentages.",
        record(city="string", days=array(record(day="string", low_c="number", high_c="number",
                                                rain_percent="integer", summary="string"))),
    ),
    example(
        "Recipe", "Medium",
        "Write a quick lemon pasta recipe for two people with four ingredients. "
        "Use each listed ingredient and keep the quantities in the steps consistent with the ingredient list.",
        record(title="string", servings={"const": 2},
               ingredients=array(record(name="string", quantity="string"), minItems=4, maxItems=4),
               steps=array("string", minItems=1)),
    ),
    example(
        "Reading list", "Medium", "Recommend four classic science fiction novels and give a one-sentence reason for each.",
        array(record(title="string", author="string", year="integer", reason="string")),
    ),
    example(
        "Expense report", "Medium",
        "Record a USD work trip with a $128 train ticket, a $210 hotel stay, and a $42 dinner. Include the total.",
        record(currency={"const": "USD"}, lines=array(record(category="string", amount="number")),
               total="number"),
    ),
    example(
        "Support ticket", "Medium",
        "Turn this report into a support ticket: the desktop app crashes on export only for CSV files over 100 MB. "
        "It happened twice after updating to version 2.4.",
        record(summary="string", impact="string", tags=array("string"),
               reproduction=record(version="string", steps=array("string"))),
    ),
    example(
        "Weekend itinerary", "Medium",
        "Plan a fictional two-day trip to Edinburgh with three activities per day. Include a time and location for each.",
        record(destination="string", days=array(record(day="string", activities=array(
            record(time="string", activity="string", location="string"))))),
    ),
    example(
        "Product comparison", "Medium",
        "Compare three fictional mechanical keyboards. Include specs and two trade-offs for each.",
        array(record(name="string", price_usd="number",
                     specs=record(layout="string", switch_type="string", wireless="boolean"),
                     tradeoffs=array("string"))),
    ),
    example(
        "Survey results", "Medium",
        "Create a report for a fictional 100-person survey on remote work. "
        "Include three questions with counts for each answer and two findings.",
        record(respondents="integer", questions=array(record(
            question="string", answers=array(record(option="string", count="integer")))),
            findings=array("string")),
    ),
    example(
        "Project roadmap", "Medium",
        "Plan the release of a neighborhood events app. Give three milestones with two tasks each, "
        "including the owner and acceptance criteria for every task.",
        record(project="string", milestones=array(record(
            name="string", target_week="integer", tasks=array(record(
                title="string", owner="string", acceptance_criteria=array("string")))))),
    ),
    fixture("Warehouse inventory", {
        "warehouse": "North Distribution Center",
        "aisles": [
            {
                "code": aisle,
                "items": [
                    {
                        "sku": f"{aisle}-{index:03d}", "name": name,
                        "on_hand": 45 + index * 6, "reserved": index % 4,
                        "reorder_point": 12, "active": True,
                    }
                    for index, name in enumerate(products, start=1)
                ],
            }
            for aisle, products in {
                "A": ["Packing tape", "Label rolls", "Small mailers", "Padded sleeves", "Corner guards",
                      "Shipping boxes", "Wrapping paper", "Stretch film"],
                "B": ["Safety glasses", "Work gloves", "Dust masks", "Ear plugs", "Floor signs",
                      "First aid kits", "Cable covers", "Utility knives"],
                "C": ["Shelf dividers", "Storage trays", "Parts bins", "Bin labels", "Pallet straps",
                      "Tote lids", "Stacking crates", "Tool hooks"],
                "D": ["USB cables", "Barcode readers", "Thermal printers", "Label dispensers",
                      "Battery packs", "Handheld scanners", "Charging docks", "Display mounts"],
            }.items()
        ],
    }),
    fixture("Service incident log", {
        "incident": "INC-482",
        "summary": "Elevated latency during the checkout rollout",
        "events": [
            {
                "minute": minute,
                "service": service,
                "region": region,
                "severity": severity,
                "message": message,
            }
            for index, region in enumerate(["us-east", "us-west", "eu-west", "ap-south"])
            for minute, service, severity, message in [
                (index * 2, "gateway", "warning", "Request latency exceeded the regional alert threshold."),
                (8 + index * 2, "checkout", "error", "Dependency timeouts caused retries on the new checkout path."),
                (16 + index * 2, "payments", "warning", "Circuit breaker opened for the affected upstream connection."),
                (24 + index * 2, "checkout", "info", "Traffic shifted to the stable release while rollback completed."),
                (32 + index * 2, "gateway", "info", "Error rates and request latency returned to their baseline."),
                (40 + index * 2, "monitoring", "info", "Regional dashboards confirmed continued recovery."),
                (48 + index * 2, "monitoring", "info", "The on-call engineer closed the regional alert."),
                (56 + index * 2, "monitoring", "info", "Synthetic checkout verified the full customer flow."),
            ]
        ],
    }),
    fixture("Transit network", {
        "agency": "Harbor City Transit",
        "routes": [
            {
                "route": str(route_id),
                "name": name,
                "frequency_minutes": frequency,
                "accessible": True,
                "stops": [
                    {
                        "id": f"{route_id}-{index:02d}", "name": stop,
                        "zone": 1 + index // 5, "minutes_from_origin": (index - 1) * 3,
                        "connections": ["bus", "rail"] if index % 4 == 0 else ["bus"],
                    }
                    for index, stop in enumerate(stops, start=1)
                ],
            }
            for route_id, name, frequency, stops in [
                (10, "Harbor Loop", 8, ["Pier Head", "Ferry Plaza", "Seaport", "Fish Market",
                    "Maritime Museum", "Harbor Square", "Old Docks", "Tide Park", "Marina", "Breakwater"]),
                (20, "Central Crosstown", 10, ["Civic Center", "Library", "City Hall", "Central Station",
                    "Theater Row", "Museum Mile", "Arts Quarter", "West Market", "Union Park", "Stadium"]),
                (30, "North Shore", 12, ["North Quay", "Oak Street", "Pine Hill", "North Station",
                    "Bayview", "Cliff Walk", "Beacon Point", "Lighthouse", "Dune Park", "Seabrook"]),
                (40, "Garden Express", 15, ["Botanical Garden", "Maple Lane", "Orchard Grove", "Parkway",
                    "Greenway", "Lakeview", "Meadow Court", "River Walk", "Elm Square", "South Terminal"]),
                (50, "University Shuttle", 6, ["Science Center", "University Gate", "College Green", "Research Park",
                    "Medical Campus", "Field House", "Sports Center", "Creek Trail", "Campus West", "Innovation Hub"]),
            ]
        ],
    }),
]
