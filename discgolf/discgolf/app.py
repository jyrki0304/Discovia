cmd# app.py
# this is the main file that runs the website
# when someone opens their browser and goes to localhost:8080
# this file is what answers them
#
# how a website works (simple version):
# 1. you type a url in your browser
# 2. your browser asks our server "hey can i have this page?"
# 3. our server reads the url and sends back the right html page
#
# to run: python3 app.py
# then go to: http://localhost:8080

import http.server  # python already has a built-in web server, cool right
import urllib.parse  # helps us read stuff from urls and forms
import uuid          # makes random unique ids (we use this for logins)
import os
import db            # our other file that talks to airtable

# this stores who is logged in right now
# it's just a dictionary that lives in memory while the server is on
# when you restart the server everyone gets logged out
SESSIONS = {}  # looks like: { "abc123": { "user_id": "rec...", "username": "dan" } }

# the shipping choices shown at checkout
SHIPPING_OPTIONS = [
    {"id": "standard",  "label": "Standard Shipping (5-7 days)",   "price": 4.99},
    {"id": "express",   "label": "Express Shipping (2-3 days)",     "price": 9.99},
    {"id": "overnight", "label": "Overnight Shipping (next day)",   "price": 19.99},
    {"id": "pickup",    "label": "Local Pickup (free)",             "price": 0.00},
]


# render: fills in html templates
# our html files have placeholders like {{name}} or {{items_html}}
# this function replaces those placeholders with real values
# kind of like mad libs - fill in the blanks

def render(template_name, **variables):
    path = os.path.join("templates", template_name)
    with open(path, "r") as f:
        html = f.read()

    # if there's an error message, wrap it in a red box
    if "error" in variables and variables["error"]:
        variables["error"] = f'<div class="error-msg">{variables["error"]}</div>'

    # swap each {{variable}} placeholder with the real value
    for key, value in variables.items():
        html = html.replace("{{" + key + "}}", str(value))

    return html


# the request handler class
# every time someone visits a page or clicks a button
# python calls one of the methods in this class automatically

class DiscGolfHandler(http.server.BaseHTTPRequestHandler):

    # -- small helper methods --------------------------------------------------

    def get_session(self):
        # check the browser's cookie to see if someone is logged in
        # cookies are small bits of text the browser saves and sends back each time
        cookies = self.headers.get("Cookie", "")
        for part in cookies.split(";"):
            part = part.strip()
            if part.startswith("session_id="):
                sid = part.split("=", 1)[1]
                return sid, SESSIONS.get(sid)
        return None, None

    def get_guest_id(self):
        # guests get a random id stored in their cookie
        # so we can remember their favorites without them logging in
        cookies = self.headers.get("Cookie", "")
        for part in cookies.split(";"):
            part = part.strip()
            if part.startswith("guest_id="):
                return part.split("=", 1)[1]
        return None

    def send_html(self, html, status=200, extra_headers=None):
        # sends an html page back to the browser
        content = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", len(content))
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)

    def redirect(self, location, extra_headers=None):
        # tells the browser to go to a different url
        self.send_response(302)
        self.send_header("Location", location)
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()

    def parse_form(self):
        # reads the data that was submitted in an html form
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8")
        return urllib.parse.parse_qs(body, keep_blank_values=True)

    def get_field(self, form, name, default=""):
        # gets one field out of the form data
        return form.get(name, [default])[0]

    def log_message(self, format, *args):
        pass  # silence the default server logs (they're too spammy)

    # -- GET requests: called when someone loads a page -----------------------

    def do_GET(self):
        # figure out which url was requested
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)  # stuff after the ? in the url

        # serve css/js/image files
        if path.startswith("/static/"):
            self.serve_static(path)
            return

        session_id, session = self.get_session()
        guest_id = self.get_guest_id()

        # match the url to the right page
        if path == "/" or path == "/home":
            self.page_home(params, session, guest_id)

        elif path == "/signup":
            self.page_signup(error="")

        elif path == "/login":
            self.page_login(error="")

        elif path == "/logout":
            self.action_logout(session_id)

        elif path == "/dashboard":
            self.page_dashboard(session)

        elif path == "/create-shop":
            self.page_create_shop(session, error="")

        elif path == "/add-item":
            self.page_add_item(session, error="")

        elif path.startswith("/item/"):
            item_id = path.split("/")[2]
            self.page_item_detail(item_id, session, guest_id)

        elif path.startswith("/shop/"):
            shop_id = path.split("/")[2]
            self.page_shop(shop_id)

        elif path == "/favorites":
            self.page_favorites(guest_id, session_id)

        elif path.startswith("/checkout/"):
            item_id = path.split("/")[2]
            self.page_checkout(item_id, error="")

        elif path.startswith("/delete-item/"):
            item_id = path.split("/")[2]
            self.action_delete_item(item_id, session)

        elif path.startswith("/favorite/"):
            item_id = path.split("/")[2]
            self.action_toggle_favorite(item_id, guest_id, session_id)

        else:
            self.send_html(render("404.html"), status=404)

    # -- POST requests: called when someone submits a form --------------------

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        session_id, session = self.get_session()
        guest_id = self.get_guest_id()
        form = self.parse_form()

        if path == "/signup":
            self.handle_signup(form)

        elif path == "/login":
            self.handle_login(form)

        elif path == "/create-shop":
            self.handle_create_shop(form, session)

        elif path == "/add-item":
            self.handle_add_item(form, session)

        elif path.startswith("/checkout/"):
            item_id = path.split("/")[2]
            self.handle_checkout(form, item_id, guest_id, session_id)

        else:
            self.redirect("/")

    # -- serves static files (css, images, etc) -------------------------------

    def serve_static(self, path):
        file_path = path.lstrip("/")
        if not os.path.exists(file_path):
            self.send_html("<h1>File not found</h1>", status=404)
            return
        ext = path.rsplit(".", 1)[-1]
        types = {
            "css": "text/css",
            "js":  "application/javascript",
            "png": "image/png",
            "jpg": "image/jpeg",
            "ico": "image/x-icon",
        }
        content_type = types.get(ext, "text/plain")
        with open(file_path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", len(data))
        self.end_headers()
        self.wfile.write(data)

    # =========================================================================
    # PAGE FUNCTIONS - each one builds and sends back one html page
    # =========================================================================

    def page_home(self, params, session, guest_id):
        # the main browse page - shows all items with optional filters

        # grab filter values from the url (e.g. ?category=disc&condition=new)
        category  = params.get("category",  [""])[0]
        condition = params.get("condition", [""])[0]
        color     = params.get("color",     [""])[0]
        brand     = params.get("brand",     [""])[0]
        min_price = params.get("min_price", [""])[0]
        max_price = params.get("max_price", [""])[0]
        search    = params.get("search",    [""])[0]

        items = db.get_items(
            category=category   or None,
            condition=condition or None,
            color=color         or None,
            brand=brand         or None,
            min_price=min_price or None,
            max_price=max_price or None,
            search=search       or None,
        )

        # build a card for each item
        items_html = ""
        for item in items:
            fav_icon = "&#9825;"  # empty heart symbol
            items_html += f"""
            <div class="item-card">
                <div class="item-badge {'badge-new' if item['condition'] == 'new' else 'badge-used'}">{item['condition'].upper()}</div>
                <div class="item-category-tag">{item['category']}</div>
                <h3 class="item-name">{item['name']}</h3>
                <p class="item-shop">{item['shop_name']}</p>
                <p class="item-desc">{item['description'][:80]}{'...' if len(item['description']) > 80 else ''}</p>
                <div class="item-meta">
                    {'<span>' + item['weight'] + '</span>' if item['weight'] else ''}
                    {'<span>' + item['color']  + '</span>' if item['color']  else ''}
                    {'<span>' + item['brand']  + '</span>' if item['brand']  else ''}
                </div>
                <div class="item-footer">
                    <span class="item-price">€{item['price']:.2f}</span>
                    <div class="item-actions">
                        <a href="/favorite/{item['id']}" class="btn-fav">{fav_icon}</a>
                        <a href="/item/{item['id']}" class="btn-view">View</a>
                    </div>
                </div>
            </div>
            """

        if not items_html:
            items_html = '<p class="no-items">No items found. Try adjusting your filters!</p>'

        # show different nav links depending on if you're logged in or not
        if session:
            nav_extra = '<a href="/dashboard">My Shop</a> <a href="/logout">Logout</a>'
        else:
            nav_extra = '<a href="/login">Seller Login</a> <a href="/signup">Create Shop</a>'

        # this little function returns "selected" if a filter is currently active
        # so the dropdown stays on the right option after you filter
        filter_vals = dict(
            category=category, condition=condition, color=color,
            brand=brand, min_price=min_price, max_price=max_price, search=search
        )

        def sel(field, val):
            return "selected" if filter_vals.get(field) == val else ""

        html = render("home.html",
            items_html=items_html,
            nav_extra=nav_extra,
            cat_disc=sel("category",  "disc"),
            cat_bag=sel("category",   "bag"),
            cat_acc=sel("category",   "accessory"),
            cond_new=sel("condition", "new"),
            cond_used=sel("condition","used"),
            search_val=search,
            color_val=color,
            brand_val=brand,
            min_price_val=min_price,
            max_price_val=max_price,
            item_count=len(items),
        )
        self.send_html(html)

    def page_signup(self, error):
        self.send_html(render("signup.html", error=error))

    def page_login(self, error):
        self.send_html(render("login.html", error=error))

    def page_dashboard(self, session):
        # seller's private page - shows their items and orders
        # if not logged in, kick them to the login page
        if not session:
            self.redirect("/login")
            return

        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/create-shop")
            return

        items  = db.get_items_by_shop(shop["id"])
        orders = db.get_orders_by_shop(shop["id"])

        # build the items table rows
        items_html = ""
        for item in items:
            items_html += f"""
            <tr>
                <td>{item['name']}</td>
                <td>{item['category']}</td>
                <td>€{item['price']:.2f}</td>
                <td>{item['condition']}</td>
                <td>{item['stock']}</td>
                <td><a href="/delete-item/{item['id']}" class="btn-delete"
                    onclick="return confirm('Delete this item?')">Delete</a></td>
            </tr>
            """
        if not items_html:
            items_html = '<tr><td colspan="6" class="empty-row">No items yet. <a href="/add-item">Add your first item!</a></td></tr>'

        # build the orders table rows
        orders_html = ""
        for order in orders:
            orders_html += f"""
            <tr>
                <td>{order['item_name']}</td>
                <td>{order['buyer_name']}</td>
                <td>{order['buyer_email']}</td>
                <td>{order['shipping_method']}</td>
                <td>€{order['total_price']:.2f}</td>
                <td>{order.get('created_at', '')[:10]}</td>
            </tr>
            """
        if not orders_html:
            orders_html = '<tr><td colspan="6" class="empty-row">No orders yet.</td></tr>'

        total_revenue = sum(o["total_price"] for o in orders)

        html = render("dashboard.html",
            username=session["username"],
            shop_name=shop["name"],
            shop_desc=shop.get("description", ""),
            shop_id=shop["id"],
            items_html=items_html,
            orders_html=orders_html,
            item_count=len(items),
            order_count=len(orders),
            total_revenue=f"{total_revenue:.2f}",
        )
        self.send_html(html)

    def page_create_shop(self, session, error):
        if not session:
            self.redirect("/login")
            return
        self.send_html(render("create_shop.html", error=error, username=session["username"]))

    def page_add_item(self, session, error):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/create-shop")
            return
        self.send_html(render("add_item.html", error=error, shop_name=shop["name"]))

    def page_item_detail(self, item_id, session, guest_id):
        # full detail page for one item
        item = db.get_item_by_id(item_id)
        if not item:
            self.send_html(render("404.html"), status=404)
            return

        # check if this guest already saved this item
        favorited = db.is_favorited(guest_id or "", item_id) if guest_id else False
        fav_label = "&#9829; Saved" if favorited else "&#9825; Save"  # filled vs empty heart

        # show buy button if in stock, otherwise show "out of stock"
        in_stock = item["stock"] > 0
        if in_stock:
            buy_btn = f'<a href="/checkout/{item["id"]}" class="btn-primary btn-large">Buy Now</a>'
        else:
            buy_btn = '<span class="out-of-stock">Out of Stock</span>'

        if session:
            nav_extra = '<a href="/dashboard">My Shop</a> <a href="/logout">Logout</a>'
        else:
            nav_extra = '<a href="/login">Seller Login</a> <a href="/signup">Create Shop</a>'

        html = render("item_detail.html",
            name=item["name"],
            description=item["description"],
            category=item["category"].title(),
            price=f"{item['price']:.2f}",
            condition=item["condition"].title(),
            color=item["color"]  or "-",
            weight=item["weight"] or "-",
            brand=item["brand"]  or "-",
            stock=item["stock"],
            shop_name=item["shop_name"],
            shop_id=item["shop_id"],
            item_id=item["id"],
            fav_label=fav_label,
            buy_btn=buy_btn,
            nav_extra=nav_extra,
        )

        # if this is the guest's first visit, give them a guest id cookie
        headers = {}
        if not guest_id:
            new_id = str(uuid.uuid4())
            headers["Set-Cookie"] = f"guest_id={new_id}; Path=/"
        self.send_html(html, extra_headers=headers if headers else None)

    def page_shop(self, shop_id):
        # public page for one seller's shop
        shop = db.get_shop_by_id(shop_id)
        if not shop:
            self.send_html(render("404.html"), status=404)
            return

        items = db.get_items_by_shop(shop_id)
        items_html = ""
        for item in items:
            items_html += f"""
            <div class="item-card">
                <div class="item-badge {'badge-new' if item['condition'] == 'new' else 'badge-used'}">{item['condition'].upper()}</div>
                <h3 class="item-name">{item['name']}</h3>
                <p class="item-desc">{item['description'][:80]}</p>
                <div class="item-footer">
                    <span class="item-price">€{item['price']:.2f}</span>
                    <a href="/item/{item['id']}" class="btn-view">View</a>
                </div>
            </div>
            """

        if not items_html:
            items_html = '<p class="no-items">This shop has no items listed yet.</p>'

        html = render("shop.html",
            shop_name=shop["name"],
            shop_desc=shop.get("description", ""),
            items_html=items_html,
            item_count=len(items),
        )
        self.send_html(html)

    def page_favorites(self, guest_id, session_id):
        # shows the items a guest has saved
        if not guest_id:
            self.send_html(render("favorites.html",
                items_html='<p class="no-items">Nothing saved yet. <a href="/">Browse items</a>!</p>'))
            return

        items = db.get_favorites(guest_id)
        items_html = ""
        for item in items:
            items_html += f"""
            <div class="item-card">
                <div class="item-badge {'badge-new' if item['condition'] == 'new' else 'badge-used'}">{item['condition'].upper()}</div>
                <h3 class="item-name">{item['name']}</h3>
                <p class="item-shop">{item['shop_name']}</p>
                <div class="item-footer">
                    <span class="item-price">€{item['price']:.2f}</span>
                    <div class="item-actions">
                        <a href="/favorite/{item['id']}" class="btn-fav">Remove</a>
                        <a href="/item/{item['id']}" class="btn-view">View</a>
                    </div>
                </div>
            </div>
            """

        if not items_html:
            items_html = '<p class="no-items">No saved items. <a href="/">Browse items!</a></p>'

        self.send_html(render("favorites.html", items_html=items_html))

    def page_checkout(self, item_id, error):
        # the buy page - fill in your name, address, shipping
        item = db.get_item_by_id(item_id)
        if not item or item["stock"] < 1:
            self.redirect("/")
            return

        # build the shipping radio buttons
        shipping_html = ""
        for opt in SHIPPING_OPTIONS:
            price_label = "Free" if opt["price"] == 0 else f"€{opt['price']:.2f}"
            shipping_html += f"""
            <label class="shipping-option">
                <input type="radio" name="shipping_method" value="{opt['id']}"
                    {'checked' if opt['id'] == 'standard' else ''}>
                <span>{opt['label']} - {price_label}</span>
            </label>
            """

        html = render("checkout.html",
            item_name=item["name"],
            item_price=f"{item['price']:.2f}",
            item_id=item["id"],
            shop_name=item["shop_name"],
            shipping_html=shipping_html,
            error=error,
        )
        self.send_html(html)

    # =========================================================================
    # ACTION FUNCTIONS - handle form submissions
    # =========================================================================

    def handle_signup(self, form):
        username = self.get_field(form, "username")
        email    = self.get_field(form, "email")
        password = self.get_field(form, "password")

        if not username or not email or not password:
            self.page_signup(error="Please fill in all fields.")
            return

        result = db.create_user(username, email, password)
        if result == "duplicate":
            self.page_signup(error="That email is already registered. Try logging in.")
            return
        if result == "error":
            self.page_signup(error="Couldn't save to database. Check Airtable token and table names.")
            return

        # sign up worked - now log them in automatically
        self.handle_login(form)

    def handle_login(self, form):
        email    = self.get_field(form, "email")
        password = self.get_field(form, "password")

        user = db.get_user_by_email(email, password)
        if not user:
            self.page_login(error="Wrong email or password. Try again!")
            return

        # create a session id and save it - this is how we remember them
        sid = str(uuid.uuid4())
        SESSIONS[sid] = {"user_id": user["id"], "username": user["username"]}

        # send the session id as a cookie to the browser
        self.redirect("/dashboard", extra_headers={"Set-Cookie": f"session_id={sid}; Path=/"})

    def action_logout(self, session_id):
        # delete their session so they're no longer logged in
        if session_id and session_id in SESSIONS:
            del SESSIONS[session_id]
        self.redirect("/", extra_headers={"Set-Cookie": "session_id=; Path=/; Max-Age=0"})

    def handle_create_shop(self, form, session):
        if not session:
            self.redirect("/login")
            return
        name        = self.get_field(form, "name")
        description = self.get_field(form, "description")
        if not name:
            self.page_create_shop(session, error="Please enter a shop name.")
            return
        db.create_shop(session["user_id"], name, description)
        self.redirect("/dashboard")

    def handle_add_item(self, form, session):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/create-shop")
            return

        name        = self.get_field(form, "name")
        description = self.get_field(form, "description")
        category    = self.get_field(form, "category")
        price_str   = self.get_field(form, "price")
        condition   = self.get_field(form, "condition")
        color       = self.get_field(form, "color")
        weight      = self.get_field(form, "weight")
        brand       = self.get_field(form, "brand")
        stock_str   = self.get_field(form, "stock", "1")

        if not all([name, category, price_str, condition]):
            self.page_add_item(session, error="Please fill in all required fields.")
            return

        try:
            price = float(price_str)
            stock = int(stock_str)
        except ValueError:
            self.page_add_item(session, error="Price and stock must be numbers.")
            return

        db.add_item(shop["id"], name, description, category,
                    price, condition, color, weight, brand, stock)
        self.redirect("/dashboard")

    def action_delete_item(self, item_id, session):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if shop:
            db.delete_item(item_id, shop["id"])
        self.redirect("/dashboard")

    def action_toggle_favorite(self, item_id, guest_id, session_id):
        # add or remove from favorites, then go back to the item page
        if not guest_id:
            guest_id = str(uuid.uuid4())
        db.toggle_favorite(guest_id, item_id)
        headers = {"Set-Cookie": f"guest_id={guest_id}; Path=/"}
        self.redirect(f"/item/{item_id}", extra_headers=headers)

    def handle_checkout(self, form, item_id, guest_id, session_id):
        item = db.get_item_by_id(item_id)
        if not item or item["stock"] < 1:
            self.redirect("/")
            return

        buyer_name      = self.get_field(form, "buyer_name")
        buyer_email     = self.get_field(form, "buyer_email")
        shipping_addr   = self.get_field(form, "shipping_address")
        shipping_method = self.get_field(form, "shipping_method", "standard")

        if not all([buyer_name, buyer_email, shipping_addr]):
            self.page_checkout(item_id, error="Please fill in all fields.")
            return

        # find the price of the chosen shipping method
        shipping_price = next(
            (o["price"] for o in SHIPPING_OPTIONS if o["id"] == shipping_method), 4.99
        )
        total = item["price"] + shipping_price

        db.create_order(item_id, buyer_name, buyer_email,
                        shipping_addr, shipping_method, total)

        html = render("confirmation.html",
            buyer_name=buyer_name,
            item_name=item["name"],
            total=f"{total:.2f}",
            shipping_method=shipping_method.title(),
        )
        self.send_html(html)


# start the server

if __name__ == "__main__":
    PORT = 8080
    server = http.server.HTTPServer(("", PORT), DiscGolfHandler)

    print("=" * 50)
    print("Disc Golf Marketplace is running!")
    print(f"Open your browser: http://localhost:{PORT}")
    print("=" * 50)
    print("Press Ctrl+C to stop")
    print("=" * 50)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
