# db.py
# this file talks to Airtable (our database in the cloud)
# instead of saving stuff to a file on my computer,
# we send messages to Airtable over the internet and it saves it for us

import requests  # lets us send messages to websites (like Airtable)

# my Airtable info - like a password + address to get into my database
TOKEN   = "pat6J2HZ30uFlCLKM.91882a62beb442688692847bcd32f1407604dfe661fe9a2638e18b1b4964507f"
BASE_ID = "appnWW1DZVleVy7mG"
URL     = f"https://api.airtable.com/v0/{BASE_ID}"

# this gets sent with every request so Airtable knows its me
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


# the main helper function
# every other function uses this one to talk to Airtable

def send_to_airtable(method, table, data=None, record_id=None, formula=None):
    url = f"{URL}/{table}"
    if record_id:
        url += f"/{record_id}"

    params = {}
    if formula:
        params["filterByFormula"] = formula

    body = {"fields": data} if data else None

    try:
        response = requests.request(method, url, headers=HEADERS, params=params, json=body)
    except Exception as e:
        print("connection error:", e)
        return None

    if not response.ok:
        print(f"airtable said no ({response.status_code}):", response.text)
        return None

    return response.json() if response.text else {}


def unwrap(record):
    if not record or "id" not in record:
        return None
    result = dict(record.get("fields", {}))
    result["id"] = record["id"]
    return result

def unwrap_list(response):
    if not response:
        return []
    return [unwrap(r) for r in response.get("records", [])]

def fill_blanks(item):
    if not item:
        return None
    if not item.get("name"):
        return None
    item.setdefault("description", "")
    item.setdefault("category",    "disc")
    item.setdefault("condition",   "used")
    item.setdefault("color",       "")
    item.setdefault("weight",      "")
    item.setdefault("brand",       "")
    item.setdefault("stock",       0)
    item.setdefault("price",       0.0)
    item.setdefault("shop_name",   "")
    item.setdefault("shop_id",     "")
    return item


# users

def create_user(username, email, password):
    already_exists = send_to_airtable("GET", "Users", formula=f"{{email}}='{email}'")
    if already_exists and already_exists.get("records"):
        return "duplicate"

    result = send_to_airtable("POST", "Users", {
        "username": username,
        "email":    email,
        "password": password,
    })
    return "ok" if result else "error"

def get_user_by_email(email, password):
    result = send_to_airtable("GET", "Users",
        formula=f"AND({{email}}='{email}', {{password}}='{password}')")
    users = unwrap_list(result)
    return users[0] if users else None

def get_user_by_id(user_id):
    result = send_to_airtable("GET", "Users", record_id=user_id)
    return unwrap(result)


# shops

def create_shop(user_id, name, description):
    send_to_airtable("POST", "Shops", {
        "user_id":     user_id,
        "name":        name,
        "description": description,
    })

def get_shop_by_user(user_id):
    result = send_to_airtable("GET", "Shops", formula=f"{{user_id}}='{user_id}'")
    shops = unwrap_list(result)
    return shops[0] if shops else None

def get_shop_by_id(shop_id):
    result = send_to_airtable("GET", "Shops", record_id=shop_id)
    return unwrap(result)


# items

def add_item(shop_id, name, description, category, price,
             condition, color, weight, brand, stock):
    send_to_airtable("POST", "Items", {
        "shop_id":     shop_id,
        "name":        name,
        "description": description,
        "category":    category,
        "price":       float(price),
        "condition":   condition,
        "color":       color,
        "weight":      weight,
        "brand":       brand,
        "stock":       int(stock),
    })

def get_items(category=None, condition=None, color=None,
              brand=None, min_price=None, max_price=None, search=None):
    filters = []

    if category:  filters.append(f"{{category}}='{category}'")
    if condition: filters.append(f"{{condition}}='{condition}'")
    if color:     filters.append(f"FIND('{color.lower()}', LOWER({{color}})) > 0")
    if brand:     filters.append(f"FIND('{brand.lower()}', LOWER({{brand}})) > 0")
    if min_price: filters.append(f"{{price}} >= {min_price}")
    if max_price: filters.append(f"{{price}} <= {max_price}")
    if search:
        filters.append(
            f"OR(FIND('{search.lower()}', LOWER({{name}})) > 0,"
            f"FIND('{search.lower()}', LOWER({{description}})) > 0)"
        )

    if len(filters) > 1:
        formula = f"AND({', '.join(filters)})"
    elif len(filters) == 1:
        formula = filters[0]
    else:
        formula = None

    result = send_to_airtable("GET", "Items", formula=formula)
    items  = unwrap_list(result)

    for item in items:
        if item:
            shop = get_shop_by_id(item.get("shop_id", ""))
            item["shop_name"] = shop["name"] if shop else "?"

    return [i for i in [fill_blanks(x) for x in items] if i]

def get_item_by_id(item_id):
    result = send_to_airtable("GET", "Items", record_id=item_id)
    item   = unwrap(result)
    if item:
        shop = get_shop_by_id(item.get("shop_id", ""))
        item["shop_name"] = shop["name"] if shop else "?"
    return fill_blanks(item)

def get_items_by_shop(shop_id):
    result = send_to_airtable("GET", "Items", formula=f"{{shop_id}}='{shop_id}'")
    return [i for i in [fill_blanks(x) for x in unwrap_list(result)] if i]

def delete_item(item_id, shop_id):
    item = get_item_by_id(item_id)
    if item and item.get("shop_id") == shop_id:
        send_to_airtable("DELETE", "Items", record_id=item_id)


# orders

def create_order(item_id, buyer_name, buyer_email,
                 shipping_address, shipping_method, total_price):
    send_to_airtable("POST", "Orders", {
        "item_id":          item_id,
        "buyer_name":       buyer_name,
        "buyer_email":      buyer_email,
        "shipping_address": shipping_address,
        "shipping_method":  shipping_method,
        "total_price":      float(total_price),
    })
    item = get_item_by_id(item_id)
    if item:
        new_stock = max(0, int(item.get("stock", 1)) - 1)
        send_to_airtable("PATCH", "Items", data={"stock": new_stock}, record_id=item_id)

def get_orders_by_shop(shop_id):
    items = get_items_by_shop(shop_id)
    if not items:
        return []

    item_ids   = [i["id"] for i in items]
    item_names = {i["id"]: i["name"] for i in items}

    id_filters = ", ".join([f"{{item_id}}='{iid}'" for iid in item_ids])
    if len(item_ids) > 1:
        formula = f"OR({id_filters})"
    else:
        formula = f"{{item_id}}='{item_ids[0]}'"

    result = send_to_airtable("GET", "Orders", formula=formula)
    orders = [o for o in unwrap_list(result) if o and o.get("item_id")]

    for order in orders:
        order["item_name"] = item_names.get(order.get("item_id", ""), "?")
    return orders


# favorites

def toggle_favorite(session_id, item_id):
    result = send_to_airtable("GET", "Favorites",
        formula=f"AND({{session_id}}='{session_id}', {{item_id}}='{item_id}')")
    existing = unwrap_list(result)

    if existing:
        send_to_airtable("DELETE", "Favorites", record_id=existing[0]["id"])
        return False
    else:
        send_to_airtable("POST", "Favorites", {"session_id": session_id, "item_id": item_id})
        return True

def get_favorites(session_id):
    result = send_to_airtable("GET", "Favorites", formula=f"{{session_id}}='{session_id}'")
    favs   = unwrap_list(result)
    items  = []
    for fav in favs:
        item = get_item_by_id(fav.get("item_id", ""))
        if item:
            items.append(item)
    return items

def is_favorited(session_id, item_id):
    result = send_to_airtable("GET", "Favorites",
        formula=f"AND({{session_id}}='{session_id}', {{item_id}}='{item_id}')")
    return bool(result and result.get("records"))