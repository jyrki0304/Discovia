import http.server
import urllib.parse
import uuid
import os
import db
from translations import TRANSLATIONS, get_lang, t

SESSIONS = {}

SHIPPING_OPTIONS = [
    {"id": "standard",  "label": "Standard Shipping (5-7 days)",   "price": 4.99},
    {"id": "express",   "label": "Express Shipping (2-3 days)",     "price": 9.99},
    {"id": "overnight", "label": "Overnight Shipping (next day)",   "price": 19.99},
    {"id": "pickup",    "label": "Local Pickup (free)",             "price": 0.00},
]


def render(template_name, **variables):
    path = os.path.join("templates", template_name)
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    if "error" in variables and variables["error"]:
        variables["error"] = f'<div class="error-msg" role="alert" aria-live="polite">{variables["error"]}</div>'
    for key, value in variables.items():
        html = html.replace("{{" + key + "}}", str(value))
    return html


def render_t(template_name, lang, **variables):
    tr = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    for key, value in tr.items():
        variables[f"t_{key}"] = value
    return render(template_name, **variables)


class DiscGolfHandler(http.server.BaseHTTPRequestHandler):

    def get_session(self):
        cookies = self.headers.get("Cookie", "")
        for part in cookies.split(";"):
            part = part.strip()
            if part.startswith("session_id="):
                sid = part.split("=", 1)[1]
                return sid, SESSIONS.get(sid)
        return None, None

    def get_guest_id(self):
        cookies = self.headers.get("Cookie", "")
        for part in cookies.split(";"):
            part = part.strip()
            if part.startswith("guest_id="):
                return part.split("=", 1)[1]
        return None

    def get_lang(self):
        cookies = self.headers.get("Cookie", "")
        return get_lang(cookies)

    def send_html(self, html, status=200, extra_headers=None):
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
        self.send_response(302)
        self.send_header("Location", location)
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()

    def parse_form(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8")
        return urllib.parse.parse_qs(body, keep_blank_values=True)

    def get_field(self, form, name, default=""):
        return form.get(name, [default])[0]

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)

        if path.startswith("/static/"):
            self.serve_static(path)
            return

        session_id, session = self.get_session()
        guest_id = self.get_guest_id()
        lang = self.get_lang()

        if path == "/" or path == "/home":
            self.page_home(params, session, guest_id, lang)
        elif path == "/signup":
            self.page_signup(error="", lang=lang)
        elif path == "/login":
            self.page_login(error="", lang=lang)
        elif path == "/logout":
            self.action_logout(session_id)
        elif path == "/dashboard":
            self.page_dashboard(session, lang)
        elif path == "/create-shop":
            self.page_create_shop(session, error="", lang=lang)
        elif path == "/add-item":
            self.page_add_item(session, error="", lang=lang)
        elif path.startswith("/edit-item/"):
            item_id = path.split("/")[2]
            self.page_edit_item(item_id, session, error="", lang=lang)
        elif path.startswith("/item/"):
            item_id = path.split("/")[2]
            self.page_item_detail(item_id, session, guest_id, lang)
        elif path.startswith("/shop/"):
            shop_id = path.split("/")[2]
            self.page_shop(shop_id, lang)
        elif path == "/favorites":
            self.page_favorites(guest_id, session_id, lang)
        elif path.startswith("/checkout/"):
            item_id = path.split("/")[2]
            self.page_checkout(item_id, error="", lang=lang)
        elif path.startswith("/delete-item/"):
            item_id = path.split("/")[2]
            self.action_delete_item(item_id, session)
        elif path.startswith("/favorite/"):
            item_id = path.split("/")[2]
            self.action_toggle_favorite(item_id, guest_id, session_id)
        elif path == "/set-lang":
            new_lang = "et" if lang == "en" else "en"
            referer = self.headers.get("Referer", "/")
            self.redirect(referer, extra_headers={"Set-Cookie": f"lang={new_lang}; Path=/"})
        else:
            self.send_html(render_t("404.html", lang), status=404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        session_id, session = self.get_session()
        guest_id = self.get_guest_id()
        lang = self.get_lang()

        if path == "/add-item":
            self.handle_add_item_multipart(session, lang)
        elif path.startswith("/edit-item/"):
            item_id = path.split("/")[2]
            self.handle_edit_item_multipart(item_id, session, lang)
        else:
            form = self.parse_form()
            if path == "/signup":
                self.handle_signup(form, lang)
            elif path == "/login":
                self.handle_login(form, lang)
            elif path == "/create-shop":
                self.handle_create_shop(form, session, lang)
            elif path.startswith("/checkout/"):
                item_id = path.split("/")[2]
                self.handle_checkout(form, item_id, guest_id, session_id, lang)
            else:
                self.redirect("/")

    def serve_static(self, path):
        file_path = path.lstrip("/")
        if not os.path.exists(file_path):
            self.send_html("<h1>File not found</h1>", status=404)
            return
        ext = path.rsplit(".", 1)[-1]
        types = {
            "css": "text/css", "js": "application/javascript",
            "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "webp": "image/webp", "gif": "image/gif", "ico": "image/x-icon"
        }
        content_type = types.get(ext, "text/plain")
        with open(file_path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", len(data))
        self.end_headers()
        self.wfile.write(data)

    def page_home(self, params, session, guest_id, lang):
        category  = params.get("category",  [""])[0]
        condition = params.get("condition", [""])[0]
        color     = params.get("color",     [""])[0]
        brand     = params.get("brand",     [""])[0]
        min_price = params.get("min_price", [""])[0]
        max_price = params.get("max_price", [""])[0]
        search    = params.get("search",    [""])[0]

        items = db.get_items(
            category=category or None, condition=condition or None,
            color=color or None, brand=brand or None,
            min_price=min_price or None, max_price=max_price or None,
            search=search or None,
        )

        tr = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
        view_label = "View" if lang == "en" else "Vaata"

        items_html = ""
        for item in items:
            cond = item['condition']
            cond_label = tr.get("home_new") if cond == "new" else tr.get("home_used")
            img_html = f'<img src="{item["image_url"]}" alt="{item["name"]}" class="item-card-img">' if item.get("image_url") else ''
            items_html += f"""
            <div class="item-card">
                {img_html}
                <div class="item-badge {'badge-new' if cond == 'new' else 'badge-used'}">{cond_label}</div>
                <div class="item-category-tag">{item['category']}</div>
                <h3 class="item-name">{item['name']}</h3>
                <p class="item-shop">{item['shop_name']}</p>
                <div class="item-footer">
                    <span class="item-price">€{item['price']:.2f}</span>
                    <div class="item-actions">
                        <a href="/favorite/{item['id']}" class="btn-fav">&#9825;</a>
                        <a href="/item/{item['id']}" class="btn-view">{view_label}</a>
                    </div>
                </div>
            </div>
            """

        if not items_html:
            items_html = f'<p class="no-items">{tr.get("home_no_items")}</p>'

        if session:
            nav_extra = f'<a href="/dashboard">{tr["nav_dashboard"]}</a> <a href="/logout">{tr["nav_logout"]}</a>'
        else:
            nav_extra = f'<a href="/login">{tr["nav_login"]}</a> <a href="/signup">{tr["nav_signup"]}</a>'

        html = render_t("home.html", lang,
            items_html=items_html, nav_extra=nav_extra,
            cat_disc="selected" if category == "disc" else "",
            cat_bag="selected" if category == "bag" else "",
            cat_acc="selected" if category == "accessory" else "",
            cond_new="selected" if condition == "new" else "",
            cond_used="selected" if condition == "used" else "",
            search_val=search, color_val=color, brand_val=brand,
            min_price_val=min_price, max_price_val=max_price,
            item_count=len(items),
        )
        self.send_html(html)

    def page_signup(self, error, lang):
        self.send_html(render_t("signup.html", lang, error=error))

    def page_login(self, error, lang):
        self.send_html(render_t("login.html", lang, error=error))

    def page_dashboard(self, session, lang):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/create-shop")
            return

        items  = db.get_items_by_shop(shop["id"])
        orders = db.get_orders_by_shop(shop["id"])
        tr = TRANSLATIONS.get(lang, TRANSLATIONS["en"])

        items_html = ""
        for item in items:
            cond_label = tr.get('home_used') if item['condition'] == 'used' else tr.get('home_new')
            cat_label = tr.get('home_disc') if item['category'] == 'disc' else tr.get('home_bag') if item['category'] == 'bag' else tr.get('home_accessory')
            items_html += f"""<tr>
                <td>{item['name']}</td><td>{cat_label}</td>
                <td>€{item['price']:.2f}</td><td>{cond_label}</td>
                <td>{item['stock']}</td>
                <td>
                    <a href="/edit-item/{item['id']}" class="btn-view btn-sm" style="margin-right:0.5rem">Edit</a>
                    <a href="/delete-item/{item['id']}" class="btn-delete" onclick="return confirm('Delete?')">Delete</a>
                </td>
            </tr>"""
        if not items_html:
            items_html = f'<tr><td colspan="6" class="empty-row"><a href="/add-item">{tr["dash_add_item"]}</a></td></tr>'

        orders_html = ""
        for order in orders:
            orders_html += f"""<tr>
                <td>{order['item_name']}</td><td>{order['buyer_name']}</td>
                <td>{order['buyer_email']}</td><td>{order['shipping_method']}</td>
                <td>€{order['total_price']:.2f}</td><td>{order.get('created_at','')[:10]}</td>
            </tr>"""
        if not orders_html:
            orders_html = '<tr><td colspan="6" class="empty-row">-</td></tr>'

        total_revenue = sum(o["total_price"] for o in orders)

        html = render_t("dashboard.html", lang,
            username=session["username"], shop_name=shop["name"],
            shop_desc=shop.get("description", ""), shop_id=shop["id"],
            items_html=items_html, orders_html=orders_html,
            item_count=len(items), order_count=len(orders),
            total_revenue=f"{total_revenue:.2f}",
        )
        self.send_html(html)

    def page_create_shop(self, session, error, lang):
        if not session:
            self.redirect("/login")
            return
        self.send_html(render_t("create_shop.html", lang, error=error, username=session["username"]))

    def page_add_item(self, session, error, lang):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/create-shop")
            return
        self.send_html(render_t("add_item.html", lang, error=error, shop_name=shop["name"]))

    def page_edit_item(self, item_id, session, error, lang):
        if not session:
            self.redirect("/login")
            return
        item = db.get_item_by_id(item_id)
        if not item:
            self.redirect("/dashboard")
            return
        self.send_html(render_t("edit_item.html", lang,
            error=error,
            item_id=item_id,
            item_name=item["name"],
            item_desc=item["description"],
            item_category=item["category"],
            item_price=item["price"],
            item_condition=item["condition"],
            item_color=item["color"],
            item_weight=item["weight"],
            item_brand=item["brand"],
            item_stock=item["stock"],
            cat_disc_sel="selected" if item["category"] == "disc" else "",
            cat_bag_sel="selected" if item["category"] == "bag" else "",
            cat_acc_sel="selected" if item["category"] == "accessory" else "",
            cond_new_sel="selected" if item["condition"] == "new" else "",
            cond_used_sel="selected" if item["condition"] == "used" else "",
        ))

    def page_item_detail(self, item_id, session, guest_id, lang):
        item = db.get_item_by_id(item_id)
        if not item:
            self.send_html(render_t("404.html", lang), status=404)
            return

        tr = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
        favorited = db.is_favorited(guest_id or "", item_id) if guest_id else False
        fav_label = "&#9829; " + tr.get("fav_remove", "Remove") if favorited else "&#9825; Save"

        in_stock = item["stock"] > 0
        if in_stock:
            buy_btn = f'<a href="/checkout/{item["id"]}" class="btn-primary btn-large">{tr.get("checkout_place_order")}</a>'
        else:
            buy_btn = f'<span class="out-of-stock">{tr.get("detail_out_of_stock")}</span>'

        if session:
            nav_extra = f'<a href="/dashboard">{tr["nav_dashboard"]}</a> <a href="/logout">{tr["nav_logout"]}</a>'
        else:
            nav_extra = f'<a href="/login">{tr["nav_login"]}</a> <a href="/signup">{tr["nav_signup"]}</a>'

        if item.get("image_url"):
            item_image = f'<img src="{item["image_url"]}" alt="{item["name"]}" class="item-detail-img">'
        else:
            item_image = '<div class="image-placeholder">🥏</div>'

        html = render_t("item_detail.html", lang,
            name=item["name"], description=item["description"],
            category=item["category"].title(), price=f"{item['price']:.2f}",
            condition=item["condition"].title(), color=item["color"] or "-",
            weight=item["weight"] if item["weight"] else "-", brand=item["brand"] or "-",
            stock=item["stock"], shop_name=item["shop_name"],
            shop_id=item["shop_id"], item_id=item["id"],
            fav_label=fav_label, buy_btn=buy_btn, nav_extra=nav_extra,
            item_image=item_image,
        )
        headers = {}
        if not guest_id:
            new_id = str(uuid.uuid4())
            headers["Set-Cookie"] = f"guest_id={new_id}; Path=/"
        self.send_html(html, extra_headers=headers if headers else None)

    def page_shop(self, shop_id, lang):
        shop = db.get_shop_by_id(shop_id)
        if not shop:
            self.send_html(render_t("404.html", lang), status=404)
            return
        tr = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
        items = db.get_items_by_shop(shop_id)
        view_label = "View" if lang == "en" else "Vaata"
        items_html = ""
        for item in items:
            cond = item['condition']
            cond_label = tr.get("home_new") if cond == "new" else tr.get("home_used")
            img_html = f'<img src="{item["image_url"]}" alt="{item["name"]}" class="item-card-img">' if item.get("image_url") else ''
            items_html += f"""<div class="item-card">
                {img_html}
                <div class="item-badge {'badge-new' if cond == 'new' else 'badge-used'}">{cond_label}</div>
                <h3 class="item-name">{item['name']}</h3>
                <p class="item-desc">{item['description'][:80]}</p>
                <div class="item-footer">
                    <span class="item-price">€{item['price']:.2f}</span>
                    <a href="/item/{item['id']}" class="btn-view">{view_label}</a>
                </div>
            </div>"""
        if not items_html:
            items_html = f'<p class="no-items">{tr.get("shop_no_items")}</p>'
        html = render_t("shop.html", lang,
            shop_name=shop["name"], shop_desc=shop.get("description", ""),
            items_html=items_html, item_count=len(items),
        )
        self.send_html(html)

    def page_favorites(self, guest_id, session_id, lang):
        tr = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
        if not guest_id:
            self.send_html(render_t("favorites.html", lang,
                items_html=f'<p class="no-items">{tr.get("fav_empty")}</p>'))
            return
        items = db.get_favorites(guest_id)
        view_label = "View" if lang == "en" else "Vaata"
        items_html = ""
        for item in items:
            cond = item['condition']
            cond_label = tr.get("home_new") if cond == "new" else tr.get("home_used")
            img_html = f'<img src="{item["image_url"]}" alt="{item["name"]}" class="item-card-img">' if item.get("image_url") else ''
            items_html += f"""<div class="item-card">
                {img_html}
                <div class="item-badge {'badge-new' if cond == 'new' else 'badge-used'}">{cond_label}</div>
                <h3 class="item-name">{item['name']}</h3>
                <p class="item-shop">{item['shop_name']}</p>
                <div class="item-footer">
                    <span class="item-price">€{item['price']:.2f}</span>
                    <div class="item-actions">
                        <a href="/favorite/{item['id']}" class="btn-fav">{tr.get("fav_remove")}</a>
                        <a href="/item/{item['id']}" class="btn-view">{view_label}</a>
                    </div>
                </div>
            </div>"""
        if not items_html:
            items_html = f'<p class="no-items">{tr.get("fav_empty")}</p>'
        self.send_html(render_t("favorites.html", lang, items_html=items_html))

    def page_checkout(self, item_id, error, lang):
        item = db.get_item_by_id(item_id)
        if not item or item["stock"] < 1:
            self.redirect("/")
            return
        shipping_html = ""
        for opt in SHIPPING_OPTIONS:
            price_label = "Free" if opt["price"] == 0 else f"€{opt['price']:.2f}"
            shipping_html += f"""<label class="shipping-option">
                <input type="radio" name="shipping_method" value="{opt['id']}" {'checked' if opt['id'] == 'standard' else ''}>
                <span>{opt['label']} - {price_label}</span>
            </label>"""
        html = render_t("checkout.html", lang,
            item_name=item["name"], item_price=f"{item['price']:.2f}",
            item_id=item["id"], shop_name=item["shop_name"],
            shipping_html=shipping_html, error=error,
        )
        self.send_html(html)

    def handle_signup(self, form, lang):
        username = self.get_field(form, "username")
        email    = self.get_field(form, "email")
        password = self.get_field(form, "password")
        if not username or not email or not password:
            self.page_signup(error="Please fill in all fields.", lang=lang)
            return
        result = db.create_user(username, email, password)
        if result == "duplicate":
            self.page_signup(error="That email is already registered.", lang=lang)
            return
        if result == "error":
            self.page_signup(error="Couldn't save to database.", lang=lang)
            return
        self.handle_login(form, lang)

    def handle_login(self, form, lang):
        email    = self.get_field(form, "email")
        password = self.get_field(form, "password")
        user = db.get_user_by_email(email, password)
        if not user:
            self.page_login(error="Wrong email or password.", lang=lang)
            return
        sid = str(uuid.uuid4())
        SESSIONS[sid] = {"user_id": user["id"], "username": user["username"]}
        self.redirect("/dashboard", extra_headers={"Set-Cookie": f"session_id={sid}; Path=/"})

    def action_logout(self, session_id):
        if session_id and session_id in SESSIONS:
            del SESSIONS[session_id]
        self.redirect("/", extra_headers={"Set-Cookie": "session_id=; Path=/; Max-Age=0"})

    def handle_create_shop(self, form, session, lang):
        if not session:
            self.redirect("/login")
            return
        name        = self.get_field(form, "name")
        description = self.get_field(form, "description")
        if not name:
            self.page_create_shop(session, error="Please enter a shop name.", lang=lang)
            return
        db.create_shop(session["user_id"], name, description)
        self.redirect("/dashboard")

    def handle_add_item_multipart(self, session, lang):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/create-shop")
            return

        content_type = self.headers.get("Content-Type", "")
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        fields = {}
        image_url = ""

        if "multipart/form-data" in content_type:
            boundary = content_type.split("boundary=")[1].encode()
            parts = body.split(b"--" + boundary)
            for part in parts:
                if b"Content-Disposition" not in part:
                    continue
                header, _, data = part.partition(b"\r\n\r\n")
                data = data.rsplit(b"\r\n", 1)[0]
                header_str = header.decode("utf-8", errors="ignore")
                if 'filename="' in header_str:
                    fname_raw = header_str.split('filename="')[1].split('"')[0]
                    if fname_raw:
                        ext = fname_raw.rsplit(".", 1)[-1].lower()
                        if ext in ["jpg", "jpeg", "png", "webp", "gif"]:
                            new_filename = f"{uuid.uuid4()}.{ext}"
                            os.makedirs("static/images", exist_ok=True)
                            with open(f"static/images/{new_filename}", "wb") as f:
                                f.write(data)
                            image_url = f"/static/images/{new_filename}"
                else:
                    if 'name="' in header_str:
                        field_name = header_str.split('name="')[1].split('"')[0]
                        fields[field_name] = data.decode("utf-8", errors="ignore")
        else:
            parsed = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True)
            fields = {k: v[0] for k, v in parsed.items()}

        name        = fields.get("name", "")
        description = fields.get("description", "")
        category    = fields.get("category", "")
        price_str   = fields.get("price", "")
        condition   = fields.get("condition", "")
        color       = fields.get("color", "")
        weight      = fields.get("weight", "")
        brand       = fields.get("brand", "")
        stock_str   = fields.get("stock", "1")

        if not all([name, category, price_str, condition]):
            self.page_add_item(session, error="Please fill in all required fields.", lang=lang)
            return
        try:
            price = float(price_str)
            stock = int(stock_str)
        except ValueError:
            self.page_add_item(session, error="Price and stock must be numbers.", lang=lang)
            return

        db.add_item(shop["id"], name, description, category, price, condition, color, weight, brand, stock, image_url)
        self.redirect("/dashboard")

    def handle_edit_item_multipart(self, item_id, session, lang):
        if not session:
            self.redirect("/login")
            return
        shop = db.get_shop_by_user(session["user_id"])
        if not shop:
            self.redirect("/dashboard")
            return

        content_type = self.headers.get("Content-Type", "")
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        fields = {}
        image_url = None

        if "multipart/form-data" in content_type:
            boundary = content_type.split("boundary=")[1].encode()
            parts = body.split(b"--" + boundary)
            for part in parts:
                if b"Content-Disposition" not in part:
                    continue
                header, _, data = part.partition(b"\r\n\r\n")
                data = data.rsplit(b"\r\n", 1)[0]
                header_str = header.decode("utf-8", errors="ignore")
                if 'filename="' in header_str:
                    fname_raw = header_str.split('filename="')[1].split('"')[0]
                    if fname_raw:
                        ext = fname_raw.rsplit(".", 1)[-1].lower()
                        if ext in ["jpg", "jpeg", "png", "webp", "gif"]:
                            new_filename = f"{uuid.uuid4()}.{ext}"
                            os.makedirs("static/images", exist_ok=True)
                            with open(f"static/images/{new_filename}", "wb") as f:
                                f.write(data)
                            image_url = f"/static/images/{new_filename}"
                else:
                    if 'name="' in header_str:
                        field_name = header_str.split('name="')[1].split('"')[0]
                        fields[field_name] = data.decode("utf-8", errors="ignore")
        else:
            parsed = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True)
            fields = {k: v[0] for k, v in parsed.items()}

        name        = fields.get("name", "")
        description = fields.get("description", "")
        category    = fields.get("category", "")
        price_str   = fields.get("price", "")
        condition   = fields.get("condition", "")
        color       = fields.get("color", "")
        weight      = fields.get("weight", "")
        brand       = fields.get("brand", "")
        stock_str   = fields.get("stock", "1")

        if not all([name, category, price_str, condition]):
            self.page_edit_item(item_id, session, error="Please fill in all required fields.", lang=lang)
            return
        try:
            price = float(price_str)
            stock = int(stock_str)
        except ValueError:
            self.page_edit_item(item_id, session, error="Price and stock must be numbers.", lang=lang)
            return

        db.edit_item(item_id, shop["id"], name, description, category, price, condition, color, weight, brand, stock, image_url)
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
        if not guest_id:
            guest_id = str(uuid.uuid4())
        db.toggle_favorite(guest_id, item_id)
        self.redirect(f"/item/{item_id}", extra_headers={"Set-Cookie": f"guest_id={guest_id}; Path=/"})

    def handle_checkout(self, form, item_id, guest_id, session_id, lang):
        item = db.get_item_by_id(item_id)
        if not item or item["stock"] < 1:
            self.redirect("/")
            return
        buyer_name      = self.get_field(form, "buyer_name")
        buyer_email     = self.get_field(form, "buyer_email")
        shipping_addr   = self.get_field(form, "shipping_address")
        shipping_method = self.get_field(form, "shipping_method", "standard")
        if not all([buyer_name, buyer_email, shipping_addr]):
            self.page_checkout(item_id, error="Please fill in all fields.", lang=lang)
            return
        shipping_price = next((o["price"] for o in SHIPPING_OPTIONS if o["id"] == shipping_method), 4.99)
        total = item["price"] + shipping_price
        db.create_order(item_id, buyer_name, buyer_email, shipping_addr, shipping_method, total)
        html = render_t("confirmation.html", lang,
            buyer_name=buyer_name, item_name=item["name"],
            total=f"{total:.2f}", shipping_method=shipping_method.title(),
        )
        self.send_html(html)


if __name__ == "__main__":
    PORT = 8080
    server = http.server.HTTPServer(("", PORT), DiscGolfHandler)
    print("=" * 50)
    print("Discovia is running!")
    print(f"Open your browser: http://localhost:{PORT}")
    print("=" * 50)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")