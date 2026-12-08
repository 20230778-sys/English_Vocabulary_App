import customtkinter as ctk
from classes import show_classes as display_classes_module
import requests
import tkinter as tk
import random
import threading
from tkinter import messagebox
from tkinter import filedialog
import shutil
from PIL import Image
import tkinter as tk
import math
import time
import copy
import hashlib
from threading import local, RLock
from concurrent.futures import ThreadPoolExecutor
from requests.adapters import HTTPAdapter

# ==================================================
# 1. CONFIGURATION
# ==================================================

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

BASE_URL = "http://127.0.0.1:8000"

NAVY = "#172B4D"
NAVY_LIGHT = "#233D63"
BLUE = "#2563EB"
BLUE_HOVER = "#1D4ED8"
BACKGROUND = "#F1F5F9"
WHITE = "#FFFFFF"
TEXT = "#243247"
MUTED = "#64748B"
GREEN = "#198754"
RED = "#DC3545"
CARD = "#FFFFFF"

token = None
current_user_profile = {}

email_entry = None
password_entry = None
login_button = None

content_frame = None
# Lưu các nút menu để cập nhật trạng thái tab đang chọn.
header_frame = None
sidebar_nav_buttons = {}
vocabulary_frame = None
search_entry = None
vocabulary_topic_select = None
vocabulary_topic_map = {}

flashcard_words = []
flashcard_index = 0
flashcard_flipped = False
flashcard_correct = 0
flashcard_wrong = 0
flashcard_answered = set()

review_words = []
review_index = 0
review_started_ids = set()

# Kết quả phân nhóm của phiên Review hiện tại
review_results = {
    "Forgot": [],
    "Hard": [],
    "Good": [],
    "Easy": []
}

practice_words = []
practice_index = 0
practice_mode = ""
practice_group = ""
practice_revealed = False

quiz_words = []
quiz_all_words = []
quiz_index = 0
quiz_score = 0
quiz_options = []
quiz_started_ids = set()
quiz_start_pending_ids = set()
quiz_topic_id = None
quiz_mode = None
quiz_source_id = None
quiz_source_name = ""
quiz_question_limit = 10
quiz_answered = False
quiz_wrong_words = []
learn_words = []
learn_index = 0
learn_score = 0


# ==================================================
# 2. LOGO
# ==================================================

def create_logo(parent, size=55):
    logo = ctk.CTkFrame(
        parent,
        width=size,
        height=size,
        corner_radius=14,
        fg_color=BLUE
    )

    logo.pack_propagate(False)

    ctk.CTkLabel(
        logo,
        text="EV",
        font=("Arial", int(size * 0.38), "bold"),
        text_color=WHITE
    ).place(relx=0.5, rely=0.5, anchor="center")

    return logo


# ==================================================
# 3. API FUNCTIONS
# ==================================================

# Reuse HTTP connections per thread. This avoids opening a new TCP connection
# for every page/API call while keeping background requests isolated.
_http_local = local()
_http_cache = {}
_http_cache_lock = RLock()
_HTTP_GET_CACHE_SECONDS = 2.0


def _get_http_session():
    session = getattr(_http_local, "session", None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(
            pool_connections=12,
            pool_maxsize=24,
            max_retries=0
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        _http_local.session = session
    return session


def _request_cache_key(method, url, kwargs):
    # Token and query/body data are part of the key so users never share cached
    # authenticated responses with one another.
    parts = [method.upper(), url]
    for key in ("params", "headers", "json", "data"):
        parts.append(repr(kwargs.get(key)))
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def api_request(method, url, **kwargs):
    method = method.upper()
    cache_key = None

    if method == "GET":
        cache_key = _request_cache_key(method, url, kwargs)
        now = time.monotonic()
        with _http_cache_lock:
            cached = _http_cache.get(cache_key)
            if cached and now - cached[0] < _HTTP_GET_CACHE_SECONDS:
                return copy.copy(cached[1])
            if cached:
                _http_cache.pop(cache_key, None)

    response = _get_http_session().request(
        method,
        url,
        **kwargs
    )

    # Any write may affect multiple screens, so invalidate cached GET data.
    if method not in ("GET", "HEAD", "OPTIONS"):
        with _http_cache_lock:
            _http_cache.clear()
    elif cache_key is not None and response.ok:
        with _http_cache_lock:
            _http_cache[cache_key] = (time.monotonic(), copy.copy(response))
            # Keep memory bounded if the user searches many different words.
            if len(_http_cache) > 256:
                oldest = sorted(_http_cache.items(), key=lambda item: item[1][0])[:64]
                for key, _ in oldest:
                    _http_cache.pop(key, None)

    return response


def api_get(url, **kwargs):
    return api_request("GET", url, **kwargs)


def api_post(url, **kwargs):
    return api_request("POST", url, **kwargs)


def api_put(url, **kwargs):
    return api_request("PUT", url, **kwargs)


def api_patch(url, **kwargs):
    return api_request("PATCH", url, **kwargs)


def api_delete(url, **kwargs):
    return api_request("DELETE", url, **kwargs)


def api_headers():
    return {
        "Authorization": f"Bearer {token}"
    }


def request_json(method, url, **kwargs):
    headers = api_headers()
    extra_headers = kwargs.pop("headers", {})
    headers.update(extra_headers)

    response = api_request(
        method,
        url,
        headers=headers,
        timeout=20,
        **kwargs
    )

    if response.status_code == 204:
        return None

    try:
        result = response.json()
    except ValueError:
        result = {}

    if not response.ok:
        detail = result.get("detail", response.text)
        raise Exception(detail)

    return result

def extract_list(data):
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in ("items", "data", "results", "vocabulary", "words"):
            if isinstance(data.get(key), list):
                return data[key]

    return []


def get_error_message(response):
    try:
        return str(response.json().get("detail", response.text))
    except (ValueError, AttributeError):
        return response.text

# ==================================================
# ASYNC TASK - KHÔNG KHÓA GIAO DIỆN
# ==================================================

page_generation = 0

# A bounded pool prevents rapid repeated clicks from spawning unlimited threads.
# API work stays off Tk's UI thread; widget updates always return via app.after.
_background_executor = ThreadPoolExecutor(
    max_workers=6,
    thread_name_prefix="EVAppWorker"
)


def run_in_background(task, on_success, on_error=None):
    """Run API/data work off the UI thread and ignore results from old pages."""
    requested_page = page_generation

    def worker():
        try:
            result = task()

            def finish_success():
                try:
                    if (app.winfo_exists()
                            and requested_page == page_generation):
                        on_success(result)
                except Exception as exc:
                    print("UI update error:", exc)

            if app.winfo_exists():
                app.after(0, finish_success)

        except Exception as exc:
            def finish_error(error=exc):
                try:
                    if (app.winfo_exists()
                            and requested_page == page_generation
                            and on_error):
                        on_error(error)
                except Exception as ui_error:
                    print("UI error:", ui_error)

            if app.winfo_exists():
                app.after(0, finish_error)

    _background_executor.submit(worker)

# ==================================================
# 4. LOGIN
# ==================================================

def login():
    global token

    email = email_entry.get().strip()
    password = password_entry.get()

    if not email or not password:
        messagebox.showwarning(
            "Warning",
            "Please enter your email and password."
        )
        return

    login_button.configure(
        text="SIGNING IN...",
        state="disabled"
    )

    app.update_idletasks()

    try:
        response = api_post(
            f"{BASE_URL}/auth/login",
            json={
                "email": email,
                "password": password
            },
            timeout=15
        )

        if response.status_code == 422:
            response = api_post(
                f"{BASE_URL}/auth/login",
                data={
                    "username": email,
                    "password": password
                },
                timeout=15
            )

        if response.status_code == 200:
            result = response.json()
            token = result.get("access_token")
            with _http_cache_lock:
                _http_cache.clear()

            if token:
                # Fetch the authenticated user's real profile for the dashboard.
                try:
                    profile_response = api_get(
                        f"{BASE_URL}/auth/me",
                        headers=api_headers(),
                        timeout=12
                    )
                    profile_response.raise_for_status()
                    global current_user_profile
                    current_user_profile = profile_response.json() or {}
                except requests.exceptions.RequestException:
                    current_user_profile = {"email": email, "full_name": email.split("@")[0]}
                show_home()
            else:
                messagebox.showerror(
                    "Login Error",
                    "Access token was not returned."
                )
        else:
            messagebox.showerror(
                "Login Failed",
                get_error_message(response)
            )

    except requests.exceptions.ConnectionError:
        messagebox.showerror(
            "Connection Error",
            "Cannot connect to Backend."
        )

    except requests.exceptions.Timeout:
        messagebox.showerror(
            "Timeout",
            "Server response timed out."
        )

    except Exception as e:
        messagebox.showerror("Error", str(e))

    finally:
        try:
            if login_button.winfo_exists():
                login_button.configure(
                    text="SIGN IN",
                    state="normal"
                )
        except Exception:
            pass



# ==================================================
# 4.1 FORGOT PASSWORD
# ==================================================

def open_forgot_password_window():

    forgot_window = ctk.CTkToplevel(app)
    forgot_window.title("Forgot Password")
    forgot_window.geometry("540x650")
    forgot_window.minsize(500, 600)
    forgot_window.resizable(False, False)
    forgot_window.configure(fg_color=BACKGROUND)
    forgot_window.grab_set()

    forgot_window.update_idletasks()
    x = (forgot_window.winfo_screenwidth() - 540) // 2
    y = (forgot_window.winfo_screenheight() - 650) // 2
    forgot_window.geometry(f"540x650+{x}+{y}")

    # ================= HEADER =================
    header = ctk.CTkFrame(
        forgot_window,
        fg_color=NAVY,
        corner_radius=0,
        height=135
    )
    header.pack(fill="x")
    header.pack_propagate(False)

    header_content = ctk.CTkFrame(header, fg_color="transparent")
    header_content.pack(pady=(13, 4))

    create_logo(header_content, 38).pack(side="left", padx=8)

    ctk.CTkLabel(
        header_content,
        text="ENGLISH VOCABULARY",
        font=("Arial", 17, "bold"),
        text_color=WHITE
    ).pack(side="left")

    ctk.CTkLabel(
        header,
        text="Reset your password",
        font=("Arial", 21, "bold"),
        text_color=WHITE
    ).pack(pady=2)

    ctk.CTkLabel(
        header,
        text="Follow the two steps to recover your account.",
        font=("Arial", 11),
        text_color="#CBD5E1"
    ).pack()

    # ================= FORM CONTAINER =================
    form = ctk.CTkFrame(
        forgot_window,
        fg_color=WHITE,
        corner_radius=18
    )
    form.pack(fill="both", expand=True, padx=22, pady=15)

    inner = ctk.CTkFrame(form, fg_color="transparent")
    inner.pack(fill="both", expand=True, padx=30, pady=22)

    # ================= STEP 1: EMAIL + OTP =================
    step1_frame = ctk.CTkFrame(inner, fg_color="transparent")
    step1_frame.pack(fill="both", expand=True)

    ctk.CTkLabel(
        step1_frame,
        text="STEP 1 — VERIFY YOUR EMAIL",
        font=("Arial", 19, "bold"),
        text_color=NAVY
    ).pack(anchor="w", pady=(0, 7))

    ctk.CTkLabel(
        step1_frame,
        text="Enter your registered email. We will send a 6-digit code to you.",
        font=("Arial", 12),
        text_color=MUTED,
        wraplength=410,
        justify="left"
    ).pack(anchor="w", pady=(0, 20))

    ctk.CTkLabel(
        step1_frame,
        text="EMAIL ADDRESS",
        font=("Arial", 11, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(0, 5))

    forgot_email_entry = ctk.CTkEntry(
        step1_frame,
        height=43,
        corner_radius=9,
        border_width=1,
        border_color="#CBD5E1",
        fg_color="#F8FAFC",
        text_color=NAVY,
        placeholder_text="Enter your registered email",
        font=("Arial", 13)
    )
    forgot_email_entry.pack(fill="x", pady=(0, 17))

    # Tự điền email từ màn hình đăng nhập nếu có
    if email_entry is not None:
        try:
            current_email = email_entry.get().strip()
            if current_email:
                forgot_email_entry.insert(0, current_email)
        except Exception:
            pass

    ctk.CTkLabel(
        step1_frame,
        text="VERIFICATION CODE",
        font=("Arial", 11, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(0, 5))

    otp_entry = ctk.CTkEntry(
        step1_frame,
        height=43,
        corner_radius=9,
        border_width=1,
        border_color="#CBD5E1",
        fg_color="#F8FAFC",
        text_color=NAVY,
        placeholder_text="Enter the 6-digit OTP",
        font=("Arial", 13)
    )
    otp_entry.pack(fill="x", pady=(0, 8))

    step1_status = ctk.CTkLabel(
        step1_frame,
        text="First, request a verification code.",
        font=("Arial", 11),
        text_color=MUTED,
        wraplength=410
    )
    step1_status.pack(pady=(2, 10))

    # Nút gửi mã được đặt ngay dưới ô nhập OTP
    send_button = ctk.CTkButton(
        step1_frame,
        text="SEND VERIFICATION CODE",
        height=45,
        corner_radius=9,
        fg_color=NAVY_LIGHT,
        hover_color=NAVY,
        text_color=WHITE,
        font=("Arial", 13, "bold")
    )
    send_button.pack(fill="x", pady=(0, 10))

    # ================= STEP 2: NEW PASSWORD =================
    step2_frame = ctk.CTkFrame(inner, fg_color="transparent")

    ctk.CTkLabel(
        step2_frame,
        text="STEP 2 — CREATE NEW PASSWORD",
        font=("Arial", 19, "bold"),
        text_color=NAVY
    ).pack(anchor="w", pady=(0, 7))

    ctk.CTkLabel(
        step2_frame,
        text="Enter and confirm your new password below.",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(anchor="w", pady=(0, 22))

    ctk.CTkLabel(
        step2_frame,
        text="NEW PASSWORD",
        font=("Arial", 11, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(0, 5))

    new_password_entry = ctk.CTkEntry(
        step2_frame,
        height=43,
        corner_radius=9,
        border_width=1,
        border_color="#CBD5E1",
        fg_color="#F8FAFC",
        text_color=NAVY,
        placeholder_text="Enter your new password",
        show="*",
        font=("Arial", 13)
    )
    new_password_entry.pack(fill="x", pady=(0, 17))

    ctk.CTkLabel(
        step2_frame,
        text="CONFIRM NEW PASSWORD",
        font=("Arial", 11, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(0, 5))

    confirm_password_entry = ctk.CTkEntry(
        step2_frame,
        height=43,
        corner_radius=9,
        border_width=1,
        border_color="#CBD5E1",
        fg_color="#F8FAFC",
        text_color=NAVY,
        placeholder_text="Confirm your new password",
        show="*",
        font=("Arial", 13)
    )
    confirm_password_entry.pack(fill="x", pady=(0, 10))

    step2_status = ctk.CTkLabel(
        step2_frame,
        text="Password must contain at least 8 characters.",
        font=("Arial", 11),
        text_color=MUTED,
        wraplength=410
    )
    step2_status.pack(pady=(3, 12))

    # ================= ACTIONS =================
    def send_reset_otp():
        email = forgot_email_entry.get().strip()

        if not email:
            step1_status.configure(
                text="Please enter your email address.",
                text_color=RED
            )
            return

        send_button.configure(state="disabled", text="SENDING...")
        forgot_window.update_idletasks()

        try:
            response = api_post(
                f"{BASE_URL}/auth/forgot-password",
                json={"email": email},
                timeout=30
            )

            if response.status_code == 200:
                step1_status.configure(
                    text="Request processed. Check your inbox and Spam folder.",
                    text_color=GREEN
                )
                send_button.configure(
                    text="RESEND VERIFICATION CODE",
                    state="normal"
                )
            else:
                step1_status.configure(
                    text=get_error_message(response),
                    text_color=RED
                )
                send_button.configure(
                    text="SEND VERIFICATION CODE",
                    state="normal"
                )

        except requests.exceptions.RequestException as e:
            step1_status.configure(
                text=f"Connection error: {e}",
                text_color=RED
            )
            send_button.configure(
                text="SEND VERIFICATION CODE",
                state="normal"
            )

    send_button.configure(command=send_reset_otp)

    def continue_to_password():
        email = forgot_email_entry.get().strip()
        otp = otp_entry.get().strip()

        if not email:
            step1_status.configure(
                text="Please enter your email address.",
                text_color=RED
            )
            return

        if len(otp) != 6 or not otp.isdigit():
            step1_status.configure(
                text="Please enter the 6-digit verification code.",
                text_color=RED
            )
            return

        # Hiện bước tạo mật khẩu. Backend sẽ xác minh OTP thực sự
        # khi người dùng gửi yêu cầu reset-password ở bước cuối.
        step1_frame.pack_forget()
        step2_frame.pack(fill="both", expand=True)
        new_password_entry.focus_set()

    continue_button = ctk.CTkButton(
        step1_frame,
        text="CONTINUE",
        height=45,
        corner_radius=9,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        text_color=WHITE,
        font=("Arial", 13, "bold"),
        command=continue_to_password
    )
    continue_button.pack(fill="x", pady=(0, 5))

    def back_to_email_step():
        step2_frame.pack_forget()
        step1_frame.pack(fill="both", expand=True)

    ctk.CTkButton(
        step2_frame,
        text="BACK",
        height=40,
        corner_radius=9,
        fg_color="transparent",
        hover_color="#EFF6FF",
        text_color=BLUE,
        border_width=1,
        border_color=BLUE,
        font=("Arial", 12, "bold"),
        command=back_to_email_step
    ).pack(fill="x", pady=(0, 9))

    def submit_new_password():
        email = forgot_email_entry.get().strip()
        otp = otp_entry.get().strip()
        new_password = new_password_entry.get()
        confirm_password = confirm_password_entry.get()

        if len(new_password) < 8:
            step2_status.configure(
                text="Password must contain at least 8 characters.",
                text_color=RED
            )
            return

        if new_password != confirm_password:
            step2_status.configure(
                text="Passwords do not match.",
                text_color=RED
            )
            return

        reset_button.configure(state="disabled", text="RESETTING...")
        forgot_window.update_idletasks()

        try:
            response = api_post(
                f"{BASE_URL}/auth/reset-password",
                json={
                    "email": email,
                    "otp": otp,
                    "new_password": new_password
                },
                timeout=30
            )

            if response.status_code == 200:
                step2_status.configure(
                    text="Password reset successfully! Returning to login...",
                    text_color=GREEN
                )

                if email_entry is not None:
                    email_entry.delete(0, "end")
                    email_entry.insert(0, email)

                if password_entry is not None:
                    password_entry.delete(0, "end")
                    password_entry.insert(0, new_password)

                reset_button.configure(text="SUCCESS")
                forgot_window.after(1800, forgot_window.destroy)
            else:
                step2_status.configure(
                    text=get_error_message(response),
                    text_color=RED
                )
                reset_button.configure(
                    text="RESET PASSWORD",
                    state="normal"
                )

        except requests.exceptions.RequestException as e:
            step2_status.configure(
                text=f"Connection error: {e}",
                text_color=RED
            )
            reset_button.configure(
                text="RESET PASSWORD",
                state="normal"
            )

    reset_button = ctk.CTkButton(
        step2_frame,
        text="RESET PASSWORD",
        height=45,
        corner_radius=9,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        text_color=WHITE,
        font=("Arial", 13, "bold"),
        command=submit_new_password
    )
    reset_button.pack(fill="x", pady=(0, 5))

    # Back to login remains visible in both steps
    ctk.CTkButton(
        inner,
        text="BACK TO LOGIN",
        height=39,
        corner_radius=9,
        fg_color="transparent",
        hover_color="#EFF6FF",
        text_color=BLUE,
        border_width=1,
        border_color=BLUE,
        font=("Arial", 12, "bold"),
        command=forgot_window.destroy
    ).pack(fill="x", pady=(8, 0))

    otp_entry.bind("<Return>", lambda event: continue_to_password())
    confirm_password_entry.bind(
        "<Return>",
        lambda event: submit_new_password()
    )

# ==================================================
# 5. WINDOW MANAGEMENT
# ==================================================

def clear_window():
    for widget in app.winfo_children():
        widget.destroy()

def clear_content():
    global page_generation

    page_generation += 1

    # Xóa nội dung trang hiện tại
    if content_frame is not None:
        for widget in content_frame.winfo_children():
            widget.destroy()

        content_frame._parent_canvas.yview_moveto(0)

    # Ẩn header bằng grid_remove vì header được quản lý bằng grid()
    if header_frame is not None:
        for widget in header_frame.winfo_children():
            widget.destroy()

        header_frame.grid_remove()


# ================= NEW MAIN-NAV PAGES =================
import json
from pathlib import Path

LOCAL_DATA_FILE = Path(__file__).with_name("user_data.json")
LOCAL_DATA = {"projects": [], "classes": []}
try:
    if LOCAL_DATA_FILE.exists():
        LOCAL_DATA.update(json.loads(LOCAL_DATA_FILE.read_text(encoding="utf-8")))
except Exception:
    pass

def save_local_data():
    LOCAL_DATA_FILE.write_text(json.dumps(LOCAL_DATA, ensure_ascii=False, indent=2), encoding="utf-8")

def current_user_key():
    return str(current_user_profile.get("id") or current_user_profile.get("email") or "guest")


def get_favorites():
    return set(
        LOCAL_DATA.setdefault("favorites_by_user", {}).get(
            current_user_key(), []
        )
    )

def favorite_word_key(item):
    if not isinstance(item, dict):
        return str(item)

    word_id = item.get("id", "")
    word = str(item.get("word", "")).strip().casefold()
    meaning = str(item.get("meaning", "")).strip().casefold()

    return f"{word_id}|{word}|{meaning}"


def is_favorite_word(item):
    favorites = get_favorites()

    if not isinstance(item, dict):
        return str(item) in favorites

    key = favorite_word_key(item)
    old_id = item.get("id")

    return (
        key in favorites
        or old_id in favorites
        or str(old_id) in favorites
    )

def toggle_favorite(item):
    # Luôn chuyển item thành một khóa dạng chuỗi.
    if isinstance(item, dict):
        word_key = favorite_word_key(item)
        word_id = item.get("id")
    else:
        word_id = item
        word_key = str(item)

    favorites = get_favorites()
    user_key = current_user_key()

    # Nếu đã yêu thích thì bỏ khỏi danh sách.
    if word_key in favorites:
        favorites.discard(word_key)

    # Hỗ trợ dữ liệu cũ chỉ lưu ID.
    elif word_id is not None and str(word_id) in favorites:
        favorites.discard(str(word_id))
        favorites.discard(word_id)

    # Nếu chưa yêu thích thì thêm vào.
    else:
        favorites.add(word_key)

    LOCAL_DATA.setdefault("favorites_by_user", {})[user_key] = sorted(
        favorites, key=str
    )

    save_local_data()


def create_favorite_button(parent, item, refresh=None):
    is_favorite = is_favorite_word(item)

    canvas = tk.Canvas(
        parent,
        width=42,
        height=38,
        bg="white",
        highlightthickness=0,
        bd=0,
        cursor="hand2"
    )

    def draw_star():
        canvas.delete("star")

        cx, cy = 21, 19
        outer_radius = 15
        inner_radius = 6.5

        points = []

        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            radius = outer_radius if i % 2 == 0 else inner_radius

            points.extend([
                cx + radius * math.cos(angle),
                cy + radius * math.sin(angle)
            ])

        canvas.create_polygon(
            points,
            fill="#F5B800" if is_favorite else "white",
            outline="#111111",
            width=2,
            joinstyle="round",
            tags="star"
        )

    def click_star(event=None):
        nonlocal is_favorite

        # Lưu trạng thái yêu thích
        toggle_favorite(item)

        # Chỉ cập nhật trạng thái của ngôi sao này
        is_favorite = is_favorite_word(item)
        draw_star()

    draw_star()
    canvas.bind("<Button-1>", click_star)

    return canvas

def load_all_vocabulary_records():
    """Lấy từ thư viện chung và tất cả My Topics, loại bản ghi trùng."""
    all_words = []

    # Từ vựng dùng chung.
    response = api_get(
        f"{BASE_URL}/vocabulary/",
        params={"skip": 0, "limit": 1000},
        headers=api_headers(),
        timeout=25
    )
    response.raise_for_status()
    all_words.extend(extract_list(response.json()))

    # Từ trong các chủ đề cá nhân, gồm cả từ tự tạo và từ được thêm vào.
    response = api_get(
        f"{BASE_URL}/my-topics/",
        headers=api_headers(),
        timeout=15
    )
    response.raise_for_status()
    my_topics = extract_list(response.json())

    for topic in my_topics:
        try:
            response = api_get(
                f"{BASE_URL}/my-topics/{topic['id']}/vocabulary",
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()
            all_words.extend(extract_list(response.json()))
        except Exception as exc:
            print(
                "Could not load personal topic vocabulary:",
                topic.get("name"),
                exc
            )

    # Loại các từ được liên kết từ thư viện chung xuất hiện nhiều lần.
    unique_words = []
    seen = set()

    for item in all_words:
        key = favorite_word_key(item)

        if key not in seen:
            seen.add(key)
            unique_words.append(item)

    return unique_words

def show_flashcard_library(favorites_only=False):
    clear_content()
    set_active_nav("Flashcards")


    # =========================
    # LOAD VOCABULARY
    # =========================
    try:
        if favorites_only:
            # Favorites vẫn lấy toàn bộ từ vựng
            all_words = load_all_vocabulary_records()
        else:
            # Mastered Vocabulary chỉ lấy từ đã Review thành công
            response = api_get(
                f"{BASE_URL}/review/mastered",
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()
            all_words = extract_list(response.json())

        if not isinstance(all_words, list):
            all_words = []

    except Exception as e:
        all_words = []
        print("Load vocabulary error:", e)

    # Loại bỏ dữ liệu trùng nhưng không giới hạn số từ mỗi topic.
    unique_words = []
    seen = set()

    for item in all_words:
        if not isinstance(item, dict):
            continue

        key = favorite_word_key(item)

        if not key or key in seen:
            continue

        seen.add(key)
        unique_words.append(item)

    all_words = unique_words

    # =========================
    # HEADER
    # =========================

    page_header(
        "My Favorite Vocabulary" if favorites_only else "Mastered Vocabulary",
        (
            "Your saved vocabulary words."
            if favorites_only
            else "Words you have successfully reviewed and remembered."
        ),
        back=show_flashcards,
        back_text="← Back to Flashcards"
    )

    # =========================
    # TOOLBAR
    # =========================
    toolbar = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    toolbar.pack(fill="x", padx=28, pady=(12, 10))

    search_entry = ctk.CTkEntry(
        toolbar,
        placeholder_text="Search vocabulary...",
        height=40,
        corner_radius=10,
        border_width=1,
        border_color="#D8E0EA",
        fg_color="white",
        text_color="#172B4D"
    )
    search_entry.pack(side="left", fill="x", expand=True, padx=(0, 12))

    total_label = ctk.CTkLabel(
        toolbar,
        text="",
        font=("Segoe UI", 12),
        text_color="#64748B"
    )
    total_label.pack(side="right")

    # =========================
    # SCROLL AREA
    # =========================
    # =========================
    # VOCABULARY LIST
    # =========================
    list_frame = ctk.CTkFrame(
        content_frame,
        fg_color="transparent",
        corner_radius=0
    )

    list_frame.pack(
        fill="both",
        expand=True,
        padx=28,
        pady=(0, 24)
    )

    # =========================
    # RENDER WORDS
    # =========================
    def render_words(*args):
        for widget in list_frame.winfo_children():
            widget.destroy()

        keyword = search_entry.get().strip().lower()

        favorites = get_favorites()

        if favorites_only:
            visible_words = [
                item for item in all_words
                if (
                    favorite_word_key(item) in favorites
                    or str(item.get("id")) in favorites
                )
            ]
        else:
            visible_words = list(all_words)

        if keyword:
            visible_words = [
                item for item in visible_words
                if keyword in str(item.get("word", "")).lower()
                or keyword in str(item.get("meaning", "")).lower()
                or keyword in str(item.get("example", "")).lower()
            ]

        total_label.configure(
            text=f"{len(visible_words)} words"
        )

        if not visible_words:
            empty_frame = ctk.CTkFrame(
                list_frame,
                fg_color="white",
                corner_radius=14,
                border_width=1,
                border_color="#E2E8F0"
            )
            empty_frame.pack(fill="x", padx=4, pady=12)

            ctk.CTkLabel(
                empty_frame,
                text=(
                    "No favorite words yet."
                    if favorites_only
                    else "You haven't mastered any words yet."
                ),
                font=("Segoe UI", 14),
                text_color="#64748B"
            ).pack(pady=28)

            return

        for item in visible_words:
            word = str(item.get("word", "") or "")
            meaning = str(item.get("meaning", "") or "")
            example = str(item.get("example", "") or "")

            # WORD CARD
            card = ctk.CTkFrame(
                list_frame,
                fg_color="white",
                corner_radius=12,
                border_width=1,
                border_color="#E2E8F0"
            )
            card.pack(
                fill="x",
                padx=4,
                pady=6
            )

            card_content = ctk.CTkFrame(
                card,
                fg_color="transparent"
            )
            card_content.pack(
                fill="x",
                padx=16,
                pady=12
            )

            # WORD + STAR
            top_row = ctk.CTkFrame(
                card_content,
                fg_color="transparent"
            )
            top_row.pack(fill="x")

            ctk.CTkLabel(
                top_row,
                text=word,
                font=("Segoe UI", 16, "bold"),
                text_color="#172B4D",
                anchor="w"
            ).pack(
                side="left",
                fill="x",
                expand=True
            )

            # Star button: no full-list refresh
            create_favorite_button(
                top_row,
                item
            ).pack(side="right")

            # MEANING
            ctk.CTkLabel(
                card_content,
                text=meaning,
                font=("Segoe UI", 13),
                text_color="#475569",
                anchor="w",
                justify="left",
                wraplength=850
            ).pack(
                fill="x",
                pady=(5, 0)
            )

            # EXAMPLE
            if example:
                ctk.CTkLabel(
                    card_content,
                    text=f"Example: {example}",
                    font=("Segoe UI", 11, "italic"),
                    text_color="#94A3B8",
                    anchor="w",
                    justify="left",
                    wraplength=850
                ).pack(
                    fill="x",
                    pady=(5, 0)
                )

    # =========================
    # SEARCH
    # =========================
    search_entry.bind(
        "<KeyRelease>",
        render_words
    )

    render_words()


def page_header(title, subtitle, back=None, back_text="← Back"):
    global header_frame

    if header_frame is None:
        print("ERROR: header_frame has not been initialized.")
        return

    if back is None:
        back = show_dashboard

    # Hiện lại header đúng vị trí grid ban đầu
    header_frame.grid(
        row=0,
        column=0,
        sticky="ew"
    )

    # Xóa header cũ
    for widget in header_frame.winfo_children():
        widget.destroy()

    head = ctk.CTkFrame(
        header_frame,
        fg_color="transparent"
    )
    head.pack(
        fill="x",
        padx=30,
        pady=(20, 15)
    )

    ctk.CTkButton(
        head,
        text=back_text,
        width=140,
        height=36,
        corner_radius=9,
        fg_color=WHITE,
        text_color=TEXT,
        hover_color="#E8EEF7",
        command=back
    ).pack(anchor="w", pady=(0, 12))

    ctk.CTkLabel(
        head,
        text=title,
        font=("Arial", 28, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        head,
        text=subtitle,
        font=("Arial", 13),
        text_color=MUTED
    ).pack(anchor="w", pady=(4, 0))
   
def topic_editor(topic=None):
    win=ctk.CTkToplevel(app); win.title("Edit shared topic" if topic else "Add shared topic"); win.geometry("460x300"); win.grab_set()
    ctk.CTkLabel(win,text="Shared topic",font=("Arial",21,"bold")).pack(pady=15)
    name=ctk.CTkEntry(win,height=40,placeholder_text="Topic name"); name.pack(fill="x",padx=24,pady=7)
    desc=ctk.CTkTextbox(win,height=90); desc.pack(fill="x",padx=24,pady=7)
    if topic: name.insert(0,topic.get("name","")); desc.insert("1.0",topic.get("description") or "")
    def save():
        if not name.get().strip(): messagebox.showwarning("Required","Enter topic name.",parent=win); return
        data={"name":name.get().strip(),"description":desc.get("1.0","end").strip()}
        try:
            if topic: r=api_put(f"{BASE_URL}/topics/{topic['id']}",json=data,headers=api_headers(),timeout=15)
            else: r=api_post(f"{BASE_URL}/topics/",json=data,headers=api_headers(),timeout=15)
            r.raise_for_status(); win.destroy(); show_topics()
        except Exception as exc: messagebox.showerror("Topic",str(exc),parent=win)
    ctk.CTkButton(win,text="SAVE TOPIC",command=save).pack(fill="x",padx=24,pady=10)

def delete_global_topic(topic):
    if not messagebox.askyesno("Delete shared topic",f"Delete '{topic.get('name')}' from the shared library?"): return
    try:
        r=api_delete(f"{BASE_URL}/topics/{topic['id']}",headers=api_headers(),timeout=15); r.raise_for_status(); show_topics()
    except Exception as exc: messagebox.showerror("Delete topic",str(exc))

def global_word_editor(item=None, on_saved=None):
    win=ctk.CTkToplevel(app); win.title("Edit shared word" if item else "Add shared word"); win.geometry("520x620"); win.grab_set()
    ctk.CTkLabel(win,text="Shared vocabulary",font=("Arial",21,"bold")).pack(pady=12)
    keys=[("word","English word"),("phonetic","Phonetic"),("part_of_speech","Part of speech"),("meaning","Meaning"),("example","Example"),("example_meaning","Example translation")]
    fields={}
    for key,label in keys:
        ctk.CTkLabel(win,text=label).pack(anchor="w",padx=22)
        e=ctk.CTkEntry(win,height=35); e.pack(fill="x",padx=22,pady=3); fields[key]=e
        if item: e.insert(0,item.get(key) or "")
    try:
        rr=api_get(f"{BASE_URL}/topics/",headers=api_headers(),timeout=12); rr.raise_for_status(); topics=rr.json()
    except Exception: topics=[]
    names=["No topic"]+[x["name"] for x in topics]; mapping={x["name"]:x["id"] for x in topics}
    menu=ctk.CTkOptionMenu(win,values=names); menu.pack(fill="x",padx=22,pady=10)
    if item:
        current=next((x["name"] for x in topics if x["id"]==item.get("topic_id")),"No topic"); menu.set(current)
    def save():
        data={k:v.get().strip() or None for k,v in fields.items()}; data["meaning"]=data["meaning"] or ""; data["topic_id"]=mapping.get(menu.get())
        if not data["word"] or not data["meaning"]: messagebox.showwarning("Required","Word and meaning are required.",parent=win); return
        try:
            if item: r=api_put(f"{BASE_URL}/vocabulary/{item['id']}",json=data,headers=api_headers(),timeout=15)
            else: r=api_post(f"{BASE_URL}/vocabulary/",json=data,headers=api_headers(),timeout=15)
            r.raise_for_status()
            win.destroy()

            if on_saved:
                on_saved()
            else:
                load_vocabulary()
        except Exception as exc: messagebox.showerror("Vocabulary",str(exc),parent=win)
    ctk.CTkButton(win,text="SAVE WORD",command=save).pack(fill="x",padx=22,pady=12)

def delete_global_word(item):
    if not messagebox.askyesno("Delete shared word",f"Delete '{item.get('word')}' from the shared library?"): return
    try:
        r=api_delete(f"{BASE_URL}/vocabulary/{item['id']}",headers=api_headers(),timeout=15); r.raise_for_status(); load_vocabulary()
    except Exception as exc: messagebox.showerror("Delete word",str(exc))


def my_topic_editor():
    win = ctk.CTkToplevel(app)
    win.title("Create My Topic")
    win.geometry("440x330")
    win.grab_set()

    ctk.CTkLabel(
        win,
        text="CREATE MY TOPIC",
        font=("Arial", 21, "bold"),
        text_color=NAVY
    ).pack(pady=(22, 15))

    ctk.CTkLabel(
        win,
        text="Topic name",
        font=("Arial", 12, "bold")
    ).pack(anchor="w", padx=25)

    name_entry = ctk.CTkEntry(
        win,
        height=40,
        placeholder_text="Example: My Travel Vocabulary"
    )
    name_entry.pack(fill="x", padx=25, pady=(5, 12))

    ctk.CTkLabel(
        win,
        text="Description",
        font=("Arial", 12, "bold")
    ).pack(anchor="w", padx=25)

    description_entry = ctk.CTkTextbox(
        win,
        height=90
    )
    description_entry.pack(fill="x", padx=25, pady=(5, 12))

    def save_topic():
        name = name_entry.get().strip()
        description = description_entry.get("1.0", "end").strip()

        if not name:
            messagebox.showwarning(
                "Required",
                "Please enter a topic name.",
                parent=win
            )
            return

        try:
            response = api_post(
                f"{BASE_URL}/my-topics/",
                json={
                    "name": name,
                    "description": description or None
                },
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()

            win.destroy()
            messagebox.showinfo(
                "Success",
                "Your topic has been created."
            )
            show_my_topics()

        except Exception as exc:
            messagebox.showerror(
                "Create Topic",
                str(exc),
                parent=win
            )

    ctk.CTkButton(
        win,
        text="CREATE TOPIC",
        height=42,
        command=save_topic
    ).pack(fill="x", padx=25, pady=(5, 18))


def show_my_topics():
    clear_content()

    page_header(
        "My Topics",
        "Create and manage your personal vocabulary topics.",
        show_topics
    )

    ctk.CTkButton(
        content_frame,
        text="+ Create My Topic",
        height=42,
        command=my_topic_editor
    ).pack(anchor="w", padx=30, pady=10)

    area = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    area.pack(
        fill="both",
        expand=True,
        padx=25,
        pady=10
    )

    try:
        response = api_get(
            f"{BASE_URL}/my-topics/",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        topics = response.json() or []

    except Exception as exc:
        messagebox.showerror("My Topics", str(exc))
        return

    if not topics:
        ctk.CTkLabel(
            area,
            text="You have not created any personal topics yet.",
            font=("Arial", 14),
            text_color=MUTED
        ).pack(pady=35)
        return

    for i, topic in enumerate(topics):
        card = ctk.CTkFrame(
            area,
            fg_color=WHITE,
            corner_radius=14,
            border_width=1,
            border_color="#E2E8F0"
        )
        card.grid(
            row=i // 2,
            column=i % 2,
            sticky="nsew",
            padx=8,
            pady=8
        )

        area.grid_columnconfigure(i % 2, weight=1)

        ctk.CTkLabel(
            card,
            text="📚  " + topic["name"],
            font=("Arial", 17, "bold"),
            text_color=NAVY
        ).pack(
            anchor="w",
            padx=16,
            pady=(17, 5)
        )

        ctk.CTkLabel(
            card,
            text=topic.get("description") or "Personal vocabulary topic",
            font=("Arial", 11),
            text_color=MUTED,
            wraplength=260,
            justify="left"
        ).pack(
            anchor="w",
            padx=16,
            pady=5
        )

        ctk.CTkButton(
            card,
            text="Manage Vocabulary",
            height=36,
            command=lambda t=topic: show_my_topic_detail(t)
        ).pack(
            fill="x",
            padx=16,
            pady=(10, 8)
        )

        ctk.CTkButton(
            card,
            text="Delete Topic",
            height=32,
            fg_color=RED,
            hover_color="#B91C1C",
            command=lambda t=topic: delete_my_topic(t)
        ).pack(
            fill="x",
            padx=16,
            pady=(0, 15)
        )


def delete_my_topic(topic):
    if not messagebox.askyesno(
        "Delete Topic",
        f"Delete your topic '{topic['name']}' and its custom words?"
    ):
        return

    try:
        response = api_delete(
            f"{BASE_URL}/my-topics/{topic['id']}",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        show_my_topics()

    except Exception as exc:
        messagebox.showerror("Delete Topic", str(exc))


def show_my_topic_detail(topic):
    clear_content()

    page_header(
        topic["name"],
        topic.get("description") or "Manage words in your personal topic.",
        show_my_topics
    )

    action = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    action.pack(fill="x", padx=30, pady=10)

    ctk.CTkButton(
        action,
        text="+ Add Existing Word",
        command=lambda: add_existing_word_to_my_topic(topic)
    ).pack(side="left", padx=(0, 8))

    ctk.CTkButton(
        action,
        text="+ Create New Word",
        command=lambda: custom_word_editor(topic)
    ).pack(side="left")

    try:
        response = api_get(
            f"{BASE_URL}/my-topics/{topic['id']}/vocabulary",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        words = response.json() or []

    except Exception as exc:
        messagebox.showerror("Vocabulary", str(exc))
        return

    area = ctk.CTkScrollableFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=12
    )
    area.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=(5, 25)
    )

    if not words:
        ctk.CTkLabel(
            area,
            text="This topic has no vocabulary yet.",
            text_color=MUTED
        ).pack(pady=30)
        return

    for word in words:
        card = ctk.CTkFrame(
            area,
            fg_color="#F1F5F9",
            corner_radius=10
        )
        card.pack(fill="x", padx=10, pady=7)

        ctk.CTkLabel(
            card,
            text=word.get("word", ""),
            font=("Arial", 16, "bold"),
            text_color=NAVY
        ).pack(anchor="w", padx=15, pady=(10, 3))

        ctk.CTkLabel(
            card,
            text=word.get("phonetic") or "",
            text_color=MUTED
        ).pack(anchor="w", padx=15)

        ctk.CTkLabel(
            card,
            text=word.get("meaning") or "",
            wraplength=650,
            justify="left"
        ).pack(anchor="w", padx=15, pady=(4, 10))

        create_favorite_button(
            card,
            word,
            refresh=lambda t=topic: show_my_topic_detail(t)
        ).pack(anchor="e", padx=15, pady=(0, 10))

    def start_this_topic():
        global flashcard_words, flashcard_index, flashcard_flipped
        global flashcard_correct, flashcard_wrong, flashcard_answered

        try:
            r = api_get(
                f"{BASE_URL}/my-topics/{topic['id']}/vocabulary",
                headers=api_headers(),
                timeout=15
            )
            r.raise_for_status()
            flashcard_words = r.json() or []

            if not flashcard_words:
                messagebox.showinfo(
                    "Flashcards",
                    "This topic has no words to study."
                )
                return

            flashcard_index = 0
            flashcard_flipped = False
            flashcard_correct = 0
            flashcard_wrong = 0
            flashcard_answered = set()

            show_flashcard()

        except Exception as exc:
            messagebox.showerror("Flashcards", str(exc))

    ctk.CTkButton(
        content_frame,
        text="▶  STUDY THIS TOPIC",
        height=44,
        command=start_this_topic
    ).pack(pady=(0, 20))


def add_existing_word_to_my_topic(topic):
    win = ctk.CTkToplevel(app)
    win.title("Add Existing Vocabulary")
    win.geometry("650x560")
    win.grab_set()

    ctk.CTkLabel(
        win,
        text="ADD WORDS FROM VOCABULARY",
        font=("Arial", 19, "bold"),
        text_color=NAVY
    ).pack(pady=15)

    search_entry = ctk.CTkEntry(
        win,
        height=40,
        placeholder_text="Search English words..."
    )
    search_entry.pack(fill="x", padx=20, pady=8)

    results = ctk.CTkScrollableFrame(
        win,
        fg_color=WHITE
    )
    results.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=10
    )

    def search_words():
        for widget in results.winfo_children():
            widget.destroy()

        try:
            r = api_get(
                f"{BASE_URL}/vocabulary/",
                params={
                    "q": search_entry.get().strip(),
                    "skip": 0,
                    "limit": 50
                },
                headers=api_headers(),
                timeout=15
            )
            r.raise_for_status()
            words = extract_list(r.json())

            if not words:
                ctk.CTkLabel(
                    results,
                    text="No vocabulary found.",
                    text_color=MUTED
                ).pack(pady=20)
                return

            for word in words:
                row = ctk.CTkFrame(
                    results,
                    fg_color="#F1F5F9",
                    corner_radius=8
                )
                row.pack(fill="x", pady=5)

                ctk.CTkLabel(
                    row,
                    text=f"{word['word']} - {word.get('meaning', '')}",
                    wraplength=390,
                    justify="left"
                ).pack(side="left", padx=10, pady=10)

                def add_word(w=word):
                    try:
                        result = api_post(
                            f"{BASE_URL}/my-topics/{topic['id']}/vocabulary/existing",
                            json={"vocabulary_id": w["id"]},
                            headers=api_headers(),
                            timeout=15
                        )
                        result.raise_for_status()
                        messagebox.showinfo(
                            "Success",
                            f"Added '{w['word']}' to your topic.",
                            parent=win
                        )
                    except Exception as exc:
                        messagebox.showerror(
                            "Add Vocabulary",
                            str(exc),
                            parent=win
                        )

                ctk.CTkButton(
                    row,
                    text="ADD",
                    width=65,
                    height=30,
                    command=add_word
                ).pack(side="right", padx=8)

        except Exception as exc:
            messagebox.showerror(
                "Search Vocabulary",
                str(exc),
                parent=win
            )

    ctk.CTkButton(
        win,
        text="SEARCH",
        command=search_words
    ).pack(fill="x", padx=20, pady=(0, 15))

    search_words()


def custom_word_editor(topic):
    win = ctk.CTkToplevel(app)
    win.title("Create Custom Vocabulary")
    win.geometry("520x650")
    win.grab_set()

    ctk.CTkLabel(
        win,
        text="CREATE YOUR OWN WORD",
        font=("Arial", 20, "bold"),
        text_color=NAVY
    ).pack(pady=15)

    fields = {}

    field_list = [
        ("word", "English word"),
        ("phonetic", "Pronunciation / Phonetic"),
        ("part_of_speech", "Part of speech"),
        ("meaning", "Meaning"),
        ("example", "Example sentence"),
        ("example_meaning", "Example translation")
    ]

    for key, label in field_list:
        ctk.CTkLabel(
            win,
            text=label,
            font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=25, pady=(5, 2))

        entry = ctk.CTkEntry(
            win,
            height=36,
            placeholder_text=label
        )
        entry.pack(fill="x", padx=25, pady=(0, 5))
        fields[key] = entry

    def save_word():
        data = {
            key: entry.get().strip() or None
            for key, entry in fields.items()
        }

        if not data["word"] or not data["meaning"]:
            messagebox.showwarning(
                "Required",
                "English word and meaning are required.",
                parent=win
            )
            return

        try:
            response = api_post(
                f"{BASE_URL}/my-topics/{topic['id']}/vocabulary/custom",
                json=data,
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()

            win.destroy()
            show_my_topic_detail(topic)

        except Exception as exc:
            messagebox.showerror(
                "Create Vocabulary",
                str(exc),
                parent=win
            )

    ctk.CTkButton(
        win,
        text="SAVE WORD",
        height=42,
        command=save_word
    ).pack(fill="x", padx=25, pady=15)


def show_topics():
    set_active_nav("Vocabulary")
    clear_content()

    # ==================================================
    # 1. PAGE HEADER
    # ==================================================
    page_header(
        "Explore Topics",
        "Discover vocabulary and build your English skills by topic."
    )

    # My Topics button
    ctk.CTkButton(
        header_frame,
        text="📚  My Topics",
        height=40,
        corner_radius=10,
        fg_color="#EFF6FF",
        hover_color="#DBEAFE",
        text_color=BLUE,
        font=("Arial", 12, "bold"),
        command=show_my_topics
    ).pack(
        anchor="w",
        padx=30,
        pady=(5, 12)
    )

    # ==================================================
    # 2. SEARCH + ADMIN ACTIONS
    # ==================================================
    toolbar = ctk.CTkFrame(
        header_frame,
        fg_color="transparent"
    )
    toolbar.pack(
        fill="x",
        padx=30,
        pady=(0, 12)
    )

    search = ctk.CTkEntry(
        toolbar,
        height=44,
        corner_radius=11,
        placeholder_text="Search topics by name or description..."
    )
    search.pack(
        side="left",
        fill="x",
        expand=True,
        padx=(0, 10)
    )

    if current_user_profile.get("role") == "admin":
        ctk.CTkButton(
            toolbar,
            text="+ Add shared topic",
            height=42,
            corner_radius=10,
            command=lambda: topic_editor()
        ).pack(side="right")

    # ==================================================
    # 3. TOPIC CARD AREA
    # ==================================================
    area = ctk.CTkFrame(
        content_frame,
        fg_color="transparent",
        corner_radius=12
    )
    area.pack(
        fill="both",
        expand=True,
        padx=22,
        pady=(0, 25)
    )

    
    # Load topics and word counts away from Tk's UI thread. The old version
    # waited here for one request per topic, freezing every navigation click.
    loading_label = ctk.CTkLabel(
        area,
        text="Loading topics...",
        font=("Arial", 14),
        text_color=MUTED
    )
    loading_label.pack(pady=45)

    def load_topics_data():
        response = api_get(
            f"{BASE_URL}/topics/",
            headers=api_headers(),
            timeout=12
        )
        response.raise_for_status()
        loaded_topics = response.json() or []

        def get_topic_word_count(topic):
            topic_id = topic.get("id")
            try:
                result = api_get(
                    f"{BASE_URL}/vocabulary/",
                    params={"topic_id": topic_id, "skip": 0, "limit": 1000},
                    headers=api_headers(),
                    timeout=15
                )
                result.raise_for_status()
                return topic_id, len(extract_list(result.json()))
            except Exception as exc:
                print(f"Count words error for topic {topic_id}:", exc)
                return topic_id, 0

        from concurrent.futures import ThreadPoolExecutor
        counts = {}
        with ThreadPoolExecutor(max_workers=6) as executor:
            for topic_id, count in executor.map(get_topic_word_count, loaded_topics):
                counts[topic_id] = count

        return loaded_topics, counts

    def display_topics_data(result):
        if not loading_label.winfo_exists():
            return
        loading_label.destroy()
        topics, topic_counts = result

        # ==================================================
        # 6. TOPIC ICONS
        # ==================================================
        topic_icons = {
            "business": "💼",
            "airport": "✈️",
            "travel": "🌍",
            "hotel": "🏨",
            "food & drink": "🍽️",
            "health": "🩺",
            "education": "🎓",
            "university": "🏫",
            "technology": "💻",
            "information technology": "🖥️",
            "programming": "⌨️",
            "science": "🔬",
            "nature": "🌿",
            "environment": "🌱",
            "family": "👨‍👩‍👧",
            "finance": "💰",
            "marketing": "📈",
            "management": "📊",
            "communication": "💬",
            "culture": "🎨",
            "shopping": "🛍️",
            "transportation": "🚆",
            "office": "🏢",
            "ielts": "📖",
            "toeic": "📝",
            "cybersecurity": "🔐",
            "daily english": "☀️",
            "social interaction": "🤝",
            "academic english": "📚"
        }

        # ==================================================
        # 7. RENDER TOPIC CARDS
        # Searching only filters existing data.
        # No additional API calls are made.
        # ==================================================
        def render(query=""):

            for widget in area.winfo_children():
                widget.destroy()

            normalized_query = query.strip().casefold()

            filtered_topics = [
                topic for topic in topics
                if normalized_query in (
                    str(topic.get("name", "")) + " " +
                    str(topic.get("description", ""))
                ).casefold()
            ]

            if not filtered_topics:
                ctk.CTkLabel(
                    area,
                    text="No topics found.",
                    font=("Arial", 14, "bold"),
                    text_color=MUTED
                ).pack(pady=45)

                ctk.CTkLabel(
                    area,
                    text="Try another keyword or create a new topic.",
                    font=("Arial", 11),
                    text_color=MUTED
                ).pack(pady=(0, 25))

                return

            for column in range(3):
                area.grid_columnconfigure(
                    column,
                    weight=1,
                    uniform="topic_cards"
                )

            for index, topic in enumerate(filtered_topics):

                topic_id = topic.get("id")
                topic_name = topic.get("name", "Topic")
                topic_description = (
                    topic.get("description")
                    or "Explore useful vocabulary in this topic."
                )

                icon = topic_icons.get(
                    str(topic_name).casefold(),
                    "📘"
                )

                word_count = topic_counts.get(topic_id, 0)

                # ------------------------------
                # CARD
                # ------------------------------
                card = ctk.CTkFrame(
                    area,
                    fg_color=WHITE,
                    corner_radius=16,
                    border_width=1,
                    border_color="#E2E8F0",
                    height=230
                )

                card.grid(
                    row=index // 3,
                    column=index % 3,
                    sticky="nsew",
                    padx=9,
                    pady=9
                )

                card.grid_propagate(False)

                # Icon area
                icon_box = ctk.CTkFrame(
                    card,
                    width=48,
                    height=48,
                    corner_radius=13,
                    fg_color="#EFF6FF"
                )
                icon_box.pack(
                    anchor="w",
                    padx=17,
                    pady=(16, 10)
                )
                icon_box.pack_propagate(False)

                ctk.CTkLabel(
                    icon_box,
                    text=icon,
                    font=("Arial", 23)
                ).place(
                    relx=0.5,
                    rely=0.5,
                    anchor="center"
                )

                # Topic name
                ctk.CTkLabel(
                    card,
                    text=topic_name,
                    font=("Arial", 16, "bold"),
                    text_color=NAVY,
                    anchor="w"
                ).pack(
                    fill="x",
                    padx=17
                )

                # Description
                ctk.CTkLabel(
                    card,
                    text=topic_description,
                    font=("Arial", 10),
                    text_color=MUTED,
                    justify="left",
                    anchor="w",
                    wraplength=260,
                    height=34
                ).pack(
                    fill="x",
                    padx=17,
                    pady=(5, 4)
                )

                # Word count
                ctk.CTkLabel(
                    card,
                    text=f"📖  {word_count} vocabulary words",
                    font=("Arial", 10, "bold"),
                    text_color=BLUE
                ).pack(
                    anchor="w",
                    padx=17,
                    pady=(2, 7)
                )

                # Actions
                action_row = ctk.CTkFrame(
                    card,
                    fg_color="transparent"
                )
                action_row.pack(
                    fill="x",
                    padx=15,
                    pady=(0, 12)
                )

                ctk.CTkButton(
                    action_row,
                    text="Explore topic  →",
                    height=34,
                    corner_radius=9,
                    font=("Arial", 11, "bold"),
                    command=lambda item=topic: show_topic_detail(item)
                ).pack(
                    side="left",
                    fill="x",
                    expand=True,
                    padx=(0, 5)
                )

                if current_user_profile.get("role") == "admin":

                    ctk.CTkButton(
                        action_row,
                        text="Edit",
                        width=55,
                        height=34,
                        corner_radius=9,
                        fg_color="#EFF6FF",
                        hover_color="#DBEAFE",
                        text_color=BLUE,
                        command=lambda item=topic: topic_editor(item)
                    ).pack(side="left", padx=3)

                    ctk.CTkButton(
                        action_row,
                        text="Delete",
                        width=65,
                        height=34,
                        corner_radius=9,
                        fg_color="#FEE2E2",
                        hover_color="#FECACA",
                        text_color=RED,
                        command=lambda item=topic: delete_global_topic(item)
                    ).pack(side="left", padx=3)

        # Initial render
        render()

        # Search without reloading from the server
        search.bind(
            "<KeyRelease>",
            lambda event: render(search.get())
        )


    def topics_load_error(exc):
        if loading_label.winfo_exists():
            loading_label.destroy()
        ctk.CTkLabel(
            area,
            text=f"Could not load topics: {exc}",
            font=("Arial", 13),
            text_color=RED,
            wraplength=650
        ).pack(pady=35)

    run_in_background(
        load_topics_data,
        display_topics_data,
        topics_load_error
    )


def show_topic_detail(topic):
    set_active_nav("Vocabulary")
    clear_content()

    page_header(
        topic.get("name", "Topic"),
        topic.get("description") or "Vocabulary in this topic.",
        show_topics
    )

    # ==================================================
    # 1. TOOLBAR
    # ==================================================
    toolbar = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    toolbar.pack(
        fill="x",
        padx=30,
        pady=(5, 12)
    )

    search_entry = ctk.CTkEntry(
        toolbar,
        height=40,
        corner_radius=10,
        placeholder_text="Search vocabulary..."
    )
    search_entry.pack(
        side="left",
        fill="x",
        expand=True,
        padx=(0, 10)
    )

    # ==================================================
    # 2. WORD LIST CONTAINER
    # Không tạo thêm CTkScrollableFrame lồng nhau.
    # ==================================================
    area = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    area.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=(0, 25)
    )

    # ==================================================
    # 3. LOAD WORDS
    # ==================================================
    try:
        response = api_get(
            f"{BASE_URL}/vocabulary/",
            params={
                "topic_id": topic.get("id"),
                "skip": 0,
                "limit": 1000
            },
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        words = extract_list(response.json())

    except Exception as exc:
        words = []

        ctk.CTkLabel(
            area,
            text=f"Could not load vocabulary: {exc}",
            font=("Arial", 13),
            text_color=RED
        ).pack(
            anchor="w",
            padx=15,
            pady=20
        )

    # ==================================================
    # 4. WORD COUNT
    # ==================================================
    count_label = ctk.CTkLabel(
        toolbar,
        text=f"{len(words)} words",
        font=("Arial", 12, "bold"),
        text_color=BLUE
    )
    count_label.pack(side="right", padx=5)

    # ==========================================
    # FLASHCARDS AND QUIZ BUTTONS
    # ==========================================
    study_bar = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    study_bar.pack(
        fill="x",
        padx=30,
        pady=(0, 12)
    )

    ctk.CTkButton(
        study_bar,
        text="📚 STUDY FLASHCARDS",
        width=190,
        height=42,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        command=lambda: start_topic_flashcards(topic, words)
    ).pack(side="left", padx=(0, 10))

    ctk.CTkButton(
        study_bar,
        text="✓ TAKE TOPIC QUIZ",
        width=190,
        height=42,
        fg_color=GREEN,
        hover_color="#146C43",
        command=lambda: start_quiz(
            topic=topic,
            topic_words=words
        )
    ).pack(side="left")

    # ==================================================
    # 5. RENDER WORD CARDS
    # ==================================================
    def render_words(query=""):

        for widget in area.winfo_children():
            widget.destroy()

        normalized_query = query.strip().casefold()

        filtered_words = [
            word for word in words
            if normalized_query in (
                str(word.get("word", "")) + " " +
                str(word.get("meaning", "")) + " " +
                str(word.get("example", "")) + " " +
                str(word.get("part_of_speech", ""))
            ).casefold()
        ]

        count_label.configure(
            text=f"{len(filtered_words)} words"
        )

        if not filtered_words:
            ctk.CTkLabel(
                area,
                text="No matching vocabulary found.",
                font=("Arial", 14),
                text_color=MUTED
            ).pack(
                pady=35
            )
            return

        for index, word in enumerate(filtered_words):

            # ------------------------------------------
            # WORD CARD
            # ------------------------------------------
            card = ctk.CTkFrame(
                area,
                fg_color=WHITE,
                corner_radius=14,
                border_width=1,
                border_color="#E2E8F0"
            )
            card.pack(
                fill="x",
                padx=3,
                pady=7
            )

            # ------------------------------------------
            # TOP ROW: WORD + PHONETIC + PART OF SPEECH
            # ------------------------------------------
            top_row = ctk.CTkFrame(
                card,
                fg_color="transparent"
            )
            top_row.pack(
                fill="x",
                padx=20,
                pady=(15, 8)
            )

            ctk.CTkLabel(
                top_row,
                text=str(word.get("word", "")),
                font=("Arial", 19, "bold"),
                text_color=BLUE,
                anchor="w"
            ).pack(
                side="left"
            )

            word_info = "   ".join(
                value for value in [
                    str(word.get("phonetic") or ""),
                    str(word.get("part_of_speech") or "")
                ]
                if value
            )

            if word_info:
                ctk.CTkLabel(
                    top_row,
                    text=word_info,
                    font=("Arial", 12),
                    text_color=MUTED,
                    anchor="w"
                ).pack(
                    side="left",
                    padx=(15, 0)
                )
            # NÚT ĐÁNH DẤU YÊU THÍCH
            create_favorite_button(
                top_row,
                word,
                refresh=lambda q=query: render_words(q)
            ).pack(side="right")
            # ------------------------------------------
            # MEANING
            # ------------------------------------------
            ctk.CTkLabel(
                card,
                text="MEANING",
                font=("Arial", 10, "bold"),
                text_color=MUTED,
                anchor="w"
            ).pack(
                fill="x",
                padx=20,
                pady=(3, 2)
            )

            ctk.CTkLabel(
                card,
                text=str(word.get("meaning") or "No meaning available."),
                font=("Arial", 13),
                text_color=TEXT,
                anchor="w",
                justify="left",
                wraplength=1050
            ).pack(
                fill="x",
                padx=20,
                pady=(0, 10)
            )

            # ------------------------------------------
            # EXAMPLE
            # ------------------------------------------
            if word.get("example"):

                ctk.CTkLabel(
                    card,
                    text="EXAMPLE",
                    font=("Arial", 10, "bold"),
                    text_color=MUTED,
                    anchor="w"
                ).pack(
                    fill="x",
                    padx=20,
                    pady=(0, 3)
                )

                ctk.CTkLabel(
                    card,
                    text=str(word.get("example")),
                    font=("Arial", 12, "italic"),
                    text_color=TEXT,
                    anchor="w",
                    justify="left",
                    wraplength=1050
                ).pack(
                    fill="x",
                    padx=20,
                    pady=(0, 5)
                )

            # ------------------------------------------
            # EXAMPLE MEANING
            # ------------------------------------------
            if word.get("example_meaning"):

                ctk.CTkLabel(
                    card,
                    text=str(word.get("example_meaning")),
                    font=("Arial", 11),
                    text_color=MUTED,
                    anchor="w",
                    justify="left",
                    wraplength=1050
                ).pack(
                    fill="x",
                    padx=20,
                    pady=(0, 10)
                )

            # ------------------------------------------
            # ADMIN EDIT BUTTON
            # ------------------------------------------
            if current_user_profile.get("role") == "admin":

                ctk.CTkButton(
                    card,
                    text="Edit word & topics",
                    width=145,
                    height=30,
                    corner_radius=8,
                    fg_color="#EFF6FF",
                    hover_color="#DBEAFE",
                    text_color=BLUE,
                    command=lambda item=word: global_word_editor(item)
                ).pack(
                    anchor="e",
                    padx=18,
                    pady=(0, 12)
                )

    # Initial render
    render_words()

    # Search locally - no additional API requests
    search_entry.bind(
        "<KeyRelease>",
        lambda event: render_words(search_entry.get())
    )


def _show_local_collection(kind, title, subtitle):
    clear_content()
    page_header(title, subtitle)
    action = ctk.CTkFrame(content_frame, fg_color="transparent")
    action.pack(fill="x", padx=30, pady=10)
    area = ctk.CTkFrame(content_frame, fg_color="transparent")
    area.pack(fill="both", expand=True, padx=25, pady=10)
    def create():
        dialog = ctk.CTkToplevel(app)
        dialog.title("Create " + title[:-1] if title.endswith("s") else title)
        dialog.geometry("440x320")
        dialog.grab_set()
        name = ctk.CTkEntry(dialog, height=42, placeholder_text="Name")
        name.pack(fill="x", padx=24, pady=(25, 10))
        desc = ctk.CTkTextbox(dialog, height=110)
        desc.pack(fill="x", padx=24, pady=8)
        desc.insert("1.0", "Description / learning goal")
        def save():
            value = name.get().strip()
            if not value:
                messagebox.showwarning("Required", "Please enter a name.", parent=dialog); return
            entry = {"name": value, "description": desc.get("1.0", "end").strip()}
            if kind == "classes": entry["code"] = "EV" + str(random.randint(1000, 9999))
            LOCAL_DATA.setdefault(kind, []).append(entry)
            save_local_data(); dialog.destroy(); _show_local_collection(kind, title, subtitle)
        ctk.CTkButton(dialog, text="Save", height=40, command=save).pack(fill="x", padx=24, pady=10)
    ctk.CTkButton(action, text="＋ Create", height=40, command=create).pack(side="left")
    if kind == "classes":
        def join():
            code_dialog = ctk.CTkToplevel(app); code_dialog.title("Join class"); code_dialog.geometry("360x210"); code_dialog.grab_set()
            ctk.CTkLabel(code_dialog, text="Join a class", font=("Arial", 20, "bold")).pack(pady=18)
            code = ctk.CTkEntry(code_dialog, height=40, placeholder_text="Enter class code"); code.pack(fill="x", padx=22, pady=8)
            def confirm():
                val = code.get().strip().upper()
                if not val: messagebox.showwarning("Required", "Enter a code.", parent=code_dialog); return
                LOCAL_DATA["classes"].append({"name": "Joined class", "description": "Joined with code " + val, "code": val})
                save_local_data(); code_dialog.destroy(); _show_local_collection(kind, title, subtitle)
            ctk.CTkButton(code_dialog, text="Join", command=confirm).pack(fill="x", padx=22, pady=10)
        ctk.CTkButton(action, text="Join with code", height=40, command=join).pack(side="left", padx=8)
    items = LOCAL_DATA.get(kind, [])
    if not items:
        ctk.CTkLabel(area, text="Nothing here yet. Create your first item!", text_color=MUTED).pack(pady=35)
    for i, item in enumerate(items):
        card = ctk.CTkFrame(area, fg_color=WHITE, corner_radius=14, border_width=1, border_color="#E2E8F0")
        card.pack(fill="x", padx=8, pady=7)
        ctk.CTkLabel(card, text=item.get("name", ""), font=("Arial", 18, "bold"), text_color=NAVY).pack(anchor="w", padx=16, pady=(12, 3))
        ctk.CTkLabel(card, text=item.get("description", ""), text_color=MUTED, wraplength=850, justify="left").pack(anchor="w", padx=16)
        if kind == "classes": ctk.CTkLabel(card, text="Class code: " + item.get("code", ""), text_color=BLUE).pack(anchor="w", padx=16, pady=4)
        def delete(index=i):
            if messagebox.askyesno("Confirm", "Delete this item?"):
                LOCAL_DATA[kind].pop(index); save_local_data(); _show_local_collection(kind, title, subtitle)
        ctk.CTkButton(card, text="Delete", width=80, fg_color="#FEE2E2", hover_color="#FECACA", text_color=RED, command=delete).pack(anchor="e", padx=14, pady=10)


def show_projects():
    set_active_nav("My Projects")
    clear_content()

    # ==========================================
    # PAGE HEADER
    # ==========================================
    header = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    header.pack(fill="x", padx=30, pady=(22, 12))

    header_left = ctk.CTkFrame(
        header,
        fg_color="transparent"
    )
    header_left.pack(side="left", fill="x", expand=True)

    ctk.CTkLabel(
        header_left,
        text="MY PROJECTS",
        font=("Arial", 28, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        header_left,
        text="Create, organize and manage your personal vocabulary collections.",
        font=("Arial", 13),
        text_color=MUTED
    ).pack(anchor="w", pady=(5, 0))

    # ==========================================
    # CREATE PROJECT
    # ==========================================
    def create():
        win = ctk.CTkToplevel(app)
        win.title("Create New Project")
        win.geometry("480x370")
        win.resizable(False, False)
        win.configure(fg_color="#F4F7FC")
        win.grab_set()

        ctk.CTkLabel(
            win,
            text="CREATE NEW PROJECT",
            font=("Arial", 23, "bold"),
            text_color=NAVY
        ).pack(pady=(25, 5))

        ctk.CTkLabel(
            win,
            text="Start organizing your own vocabulary.",
            font=("Arial", 13),
            text_color=MUTED
        ).pack(pady=(0, 18))

        form = ctk.CTkFrame(
            win,
            fg_color=WHITE,
            corner_radius=15
        )
        form.pack(fill="both", expand=True, padx=25, pady=(0, 22))

        ctk.CTkLabel(
            form,
            text="Project name",
            font=("Arial", 13, "bold"),
            text_color=NAVY
        ).pack(anchor="w", padx=20, pady=(20, 6))

        name = ctk.CTkEntry(
            form,
            height=42,
            corner_radius=9,
            placeholder_text="E.g. Business English"
        )
        name.pack(fill="x", padx=20)

        ctk.CTkLabel(
            form,
            text="Description",
            font=("Arial", 13, "bold"),
            text_color=NAVY
        ).pack(anchor="w", padx=20, pady=(15, 6))

        desc = ctk.CTkTextbox(
            form,
            height=85,
            corner_radius=9
        )
        desc.pack(fill="x", padx=20)

        def save():
            project_name = name.get().strip()
            project_description = desc.get("1.0", "end").strip()

            if not project_name:
                messagebox.showwarning(
                    "Required",
                    "Please enter a project name."
                )
                return

            try:
                response = api_post(
                    f"{BASE_URL}/projects/",
                    json={
                        "name": project_name,
                        "description": project_description
                    },
                    headers=api_headers(),
                    timeout=15
                )
                response.raise_for_status()

                win.destroy()
                load_projects()

                messagebox.showinfo(
                    "Success",
                    "Your project has been created successfully!"
                )

            except Exception as exc:
                messagebox.showerror("Create Project", str(exc))

        ctk.CTkButton(
            form,
            text="CREATE PROJECT",
            height=42,
            corner_radius=9,
            fg_color=BLUE,
            hover_color=BLUE_HOVER,
            font=("Arial", 13, "bold"),
            command=save
        ).pack(fill="x", padx=20, pady=18)

    ctk.CTkButton(
        header,
        text="+  CREATE PROJECT",
        width=175,
        height=43,
        corner_radius=10,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        font=("Arial", 13, "bold"),
        command=create
    ).pack(side="right", padx=(10, 0))

    # ==========================================
    # PROJECT SUMMARY
    # ==========================================
    summary = ctk.CTkFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=14,
        border_width=1,
        border_color="#E2E8F0"
    )
    summary.pack(fill="x", padx=30, pady=12)

    ctk.CTkLabel(
        summary,
        text="📁",
        font=("Arial", 27),
        text_color=BLUE
    ).pack(side="left", padx=(20, 12), pady=15)

    summary_text = ctk.CTkFrame(
        summary,
        fg_color="transparent"
    )
    summary_text.pack(side="left", pady=12)

    ctk.CTkLabel(
        summary_text,
        text="YOUR LEARNING SPACE",
        font=("Arial", 12, "bold"),
        text_color=MUTED
    ).pack(anchor="w")

    project_count_label = ctk.CTkLabel(
        summary_text,
        text="Loading projects...",
        font=("Arial", 17, "bold"),
        text_color=NAVY
    )
    project_count_label.pack(anchor="w", pady=(3, 0))

    # ==========================================
    # SEARCH AND FILTER BAR
    # ==========================================
    toolbar = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    toolbar.pack(fill="x", padx=30, pady=(12, 5))

    search_entry = ctk.CTkEntry(
        toolbar,
        height=42,
        corner_radius=10,
        placeholder_text="🔍  Search your projects..."
    )
    search_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))

    ctk.CTkButton(
        toolbar,
        text="↻  REFRESH",
        width=115,
        height=42,
        corner_radius=9,
        fg_color=NAVY_LIGHT,
        hover_color=NAVY,
        command=lambda: load_projects()
    ).pack(side="right")

    # ==========================================
    # PROJECT GRID
    # ==========================================
    area = ctk.CTkScrollableFrame(
        content_frame,
        fg_color="transparent",
        scrollbar_button_color="#AAB8CC",
        scrollbar_button_hover_color=BLUE
    )
    area.pack(
        fill="both",
        expand=True,
        padx=25,
        pady=(8, 15)
    )

    projects_cache = []

    def render_projects():
        for widget in area.winfo_children():
            widget.destroy()

        query = search_entry.get().strip().casefold()

        filtered = [
            p for p in projects_cache
            if query in (
                str(p.get("name", "")) + " " +
                str(p.get("description", ""))
            ).casefold()
        ]

        if not filtered:
            empty = ctk.CTkFrame(
                area,
                fg_color=WHITE,
                corner_radius=16
            )
            empty.pack(fill="x", padx=8, pady=20)

            ctk.CTkLabel(
                empty,
                text="📂",
                font=("Arial", 42),
                text_color=BLUE
            ).pack(pady=(25, 8))

            empty_text = (
                "No matching projects found."
                if projects_cache
                else "You haven't created any projects yet."
            )

            ctk.CTkLabel(
                empty,
                text=empty_text,
                font=("Arial", 17, "bold"),
                text_color=NAVY
            ).pack(pady=5)

            ctk.CTkLabel(
                empty,
                text="Create a project to start building your vocabulary collection.",
                font=("Arial", 12),
                text_color=MUTED
            ).pack(pady=(0, 15))

            if not projects_cache:
                ctk.CTkButton(
                    empty,
                    text="+ CREATE YOUR FIRST PROJECT",
                    height=40,
                    command=create
                ).pack(pady=(0, 25))

            return

        # Two-column project layout
        area.grid_columnconfigure(0, weight=1)
        area.grid_columnconfigure(1, weight=1)

        for index, project in enumerate(filtered):
            row = index // 2
            col = index % 2

            card = ctk.CTkFrame(
                area,
                fg_color=WHITE,
                corner_radius=15,
                border_width=1,
                border_color="#E2E8F0"
            )
            card.grid(
                row=row,
                column=col,
                sticky="nsew",
                padx=8,
                pady=8
            )

            # Card heading
            card_header = ctk.CTkFrame(
                card,
                fg_color="transparent"
            )
            card_header.pack(
                fill="x",
                padx=16,
                pady=(16, 8)
            )

            ctk.CTkLabel(
                card_header,
                text="📘",
                font=("Arial", 25),
                text_color=BLUE
            ).pack(side="left", padx=(0, 10))

            name_frame = ctk.CTkFrame(
                card_header,
                fg_color="transparent"
            )
            name_frame.pack(side="left", fill="x", expand=True)

            ctk.CTkLabel(
                name_frame,
                text=project.get("name", "Untitled Project"),
                font=("Arial", 17, "bold"),
                text_color=NAVY,
                anchor="w"
            ).pack(fill="x")

            ctk.CTkLabel(
                name_frame,
                text="PERSONAL VOCABULARY PROJECT",
                font=("Arial", 9, "bold"),
                text_color=BLUE,
                anchor="w"
            ).pack(fill="x", pady=(3, 0))

            # Description
            description = (
                project.get("description")
                or "Build and organize your own vocabulary topics."
            )

            ctk.CTkLabel(
                card,
                text=description,
                font=("Arial", 12),
                text_color=MUTED,
                wraplength=340,
                justify="left",
                anchor="w",
                height=45
            ).pack(
                fill="x",
                padx=18,
                pady=(3, 10)
            )

            # Divider
            ctk.CTkFrame(
                card,
                height=1,
                fg_color="#E8EDF5"
            ).pack(fill="x", padx=15, pady=5)

            # Actions
            actions = ctk.CTkFrame(
                card,
                fg_color="transparent"
            )
            actions.pack(
                fill="x",
                padx=12,
                pady=(7, 13)
            )

            ctk.CTkButton(
                actions,
                text="OPEN PROJECT",
                height=36,
                corner_radius=8,
                fg_color=BLUE,
                hover_color=BLUE_HOVER,
                font=("Arial", 11, "bold"),
                command=lambda p=project: show_project_detail(p)
            ).pack(side="left", expand=True, fill="x", padx=3)

            ctk.CTkButton(
                actions,
                text="EDIT",
                width=65,
                height=36,
                corner_radius=8,
                fg_color=NAVY_LIGHT,
                hover_color=NAVY,
                font=("Arial", 11, "bold"),
                command=lambda p=project: edit_project(p)
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                actions,
                text="DELETE",
                width=75,
                height=36,
                corner_radius=8,
                fg_color="#FEE2E2",
                hover_color="#FECACA",
                text_color=RED,
                font=("Arial", 11, "bold"),
                command=lambda p=project: delete_project(p)
            ).pack(side="left", padx=3)

    # ==========================================
    # LOAD PROJECTS FROM FASTAPI
    # ==========================================
    def load_projects():
        for widget in area.winfo_children():
            widget.destroy()

        project_count_label.configure(
            text="Loading projects..."
        )

        try:
            response = api_get(
                f"{BASE_URL}/projects/",
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()

            data = response.json()

            if isinstance(data, dict):
                projects = data.get("items", data.get("projects", []))
            else:
                projects = data

            if not isinstance(projects, list):
                projects = []

            projects_cache.clear()
            projects_cache.extend(projects)

            project_count_label.configure(
                text=f"{len(projects_cache)} projects available"
            )

            render_projects()

        except Exception as exc:
            project_count_label.configure(
                text="Unable to load projects"
            )

            ctk.CTkLabel(
                area,
                text=f"Cannot load projects: {exc}",
                font=("Arial", 13),
                text_color=RED
            ).pack(pady=30)

    search_entry.bind(
        "<KeyRelease>",
        lambda event: render_projects()
    )

    load_projects()

def edit_project(project):
    win=ctk.CTkToplevel(app); win.title("Edit project"); win.geometry("460x300"); win.grab_set()
    ctk.CTkLabel(win,text="Edit project",font=("Arial",21,"bold")).pack(pady=18)
    name=ctk.CTkEntry(win,height=40); name.insert(0,project.get("name","")); name.pack(fill="x",padx=24,pady=8)
    desc=ctk.CTkTextbox(win,height=80); desc.pack(fill="x",padx=24,pady=8); desc.insert("1.0",project.get("description") or "")
    def save():
        try:
            r=api_put(f"{BASE_URL}/projects/{project['id']}",json={"name":name.get().strip(),"description":desc.get("1.0","end").strip()},headers=api_headers(),timeout=15); r.raise_for_status(); win.destroy(); show_projects()
        except Exception as exc: messagebox.showerror("Project",str(exc))
    ctk.CTkButton(win,text="SAVE",command=save).pack(fill="x",padx=24,pady=10)

def delete_project(project):
    if not messagebox.askyesno("Delete project",f"Delete '{project.get('name')}' and its project-only content?"): return
    try:
        r=api_delete(f"{BASE_URL}/projects/{project['id']}",headers=api_headers(),timeout=15); r.raise_for_status(); show_projects()
    except Exception as exc: messagebox.showerror("Delete project",str(exc))


def show_project_detail(project):
    pid = project["id"]

    clear_content()

    page_header(
        project.get("name", "Project"),
        "Organize your vocabulary into personal topics.",
        show_projects
    )

    def request_json(method, url, **kwargs):
        r = api_request(
            method,
            url,
            headers=api_headers(),
            timeout=15,
            **kwargs
        )
        r.raise_for_status()
        return r.json() if r.content else {}

    # ================= TOPIC MAIN AREA =================

    main_area = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )

    main_area.pack(
        fill="x",
        expand=False,
        padx=28,
        pady=12
    )

    current_topic = {"id": None, "name": ""}

    # ================= TOPIC GRID PAGE =================
    
    
    def show_topic_grid():
        current_topic["id"] = None
        current_topic["name"] = ""

        for widget in main_area.winfo_children():
            widget.destroy()

        try:
            topics = request_json(
                "GET",
                f"{BASE_URL}/projects/{pid}/topics"
            )
        except Exception as exc:
            messagebox.showerror("Topics", str(exc))
            return

        # ================= TOP BAR =================

        top_bar = ctk.CTkFrame(
            main_area,
            fg_color="transparent"
        )
        top_bar.pack(fill="x", pady=(0, 18))

        ctk.CTkLabel(
            top_bar,
            text="MY TOPICS",
            font=("Arial", 22, "bold"),
            text_color=NAVY
        ).pack(side="left")

        ctk.CTkButton(
            top_bar,
            text="+ Create Topic",
            width=145,
            height=40,
            corner_radius=10,
            fg_color=BLUE,
            hover_color="#245FC0",
            command=create_topic
        ).pack(side="right")

        ctk.CTkLabel(
            main_area,
            text="Choose a topic to manage your vocabulary.",
            font=("Arial", 13),
            text_color=TEXT
        ).pack(
            anchor="w",
            pady=(0, 16)
        )

        # ================= TOPIC GRID =================
        # Khung thường, không tạo thêm thanh cuộn.
        # content_frame bên ngoài sẽ tự cuộn khi nội dung dài.

        grid_area = ctk.CTkFrame(
            main_area,
            fg_color="transparent"
        )

        grid_area.pack(
            fill="x",
            expand=False
        )

        # Chia 3 cột bằng nhau
        for col in range(3):
            grid_area.grid_columnconfigure(
                col,
                weight=1
            )

        if not topics:
            ctk.CTkLabel(
                grid_area,
                text="No topics yet. Create your first topic!",
                font=("Arial", 15),
                text_color=TEXT
            ).pack(pady=50)
            return

        # ================= TOPIC CARDS =================

        icon_colors = [
            ("#EAF1FF", "#3478E5"),
            ("#E8F7F0", "#21966A"),
            ("#FFF2E5", "#E58B36"),
            ("#F2ECFF", "#805AD5"),
            ("#FFECEF", "#D94F70")
        ]

        for index, topic in enumerate(topics):
            row = index // 3
            col = index % 3

            bg_color, icon_color = icon_colors[
                index % len(icon_colors)
            ]

            card = ctk.CTkFrame(
                grid_area,
                fg_color=WHITE,
                corner_radius=16,
                border_width=1,
                border_color="#E1E8F2",
                height=155
            )

            card.grid(
                row=row,
                column=col,
                padx=10,
                pady=10,
                sticky="nsew"
            )

            card.grid_propagate(False)

            icon_box = ctk.CTkFrame(
                card,
                fg_color=bg_color,
                corner_radius=12,
                width=48,
                height=48
            )

            icon_box.pack(
                anchor="w",
                padx=16,
                pady=(15, 8)
            )

            icon_box.pack_propagate(False)

            ctk.CTkLabel(
                icon_box,
                text="📁",
                font=("Arial", 23)
            ).pack(expand=True)

            ctk.CTkLabel(
                card,
                text=topic.get("name", "Untitled Topic"),
                font=("Arial", 16, "bold"),
                text_color=NAVY
            ).pack(
                anchor="w",
                padx=16,
                pady=(3, 0)
            )

            ctk.CTkLabel(
                card,
                text="Click to open topic  →",
                font=("Arial", 11),
                text_color="#8290A5"
            ).pack(
                anchor="w",
                padx=16,
                pady=(4, 10)
            )

            def open_card(event=None, selected_topic=topic):
                show_topic_detail(selected_topic)

            card.bind("<Button-1>", open_card)

            for child in card.winfo_children():
                child.bind("<Button-1>", open_card)


    # ================= TOPIC DETAIL PAGE =================

    def show_topic_detail(topic):
        current_topic["id"] = topic["id"]
        current_topic["name"] = topic.get("name", "Topic")

        for widget in main_area.winfo_children():
            widget.destroy()

        topic_id = topic["id"]

        header = ctk.CTkFrame(
            main_area,
            fg_color="transparent"
        )
        header.pack(fill="x", pady=(0, 15))

        ctk.CTkButton(
            header,
            text="← Back to My Topics",
            width=155,
            height=36,
            fg_color="#EAF1FF",
            hover_color="#D9E6FC",
            text_color=NAVY,
            command=show_topic_grid
        ).pack(side="left")

        ctk.CTkLabel(
            main_area,
            text=topic.get("name", "Topic"),
            font=("Arial", 24, "bold"),
            text_color=NAVY
        ).pack(anchor="w", pady=(5, 4))

        ctk.CTkLabel(
            main_area,
            text="Manage the vocabulary in this topic.",
            font=("Arial", 13),
            text_color=TEXT
        ).pack(anchor="w", pady=(0, 15))

        action_bar = ctk.CTkFrame(
            main_area,
            fg_color="transparent"
        )
        action_bar.pack(fill="x", pady=(0, 12))

        ctk.CTkButton(
            action_bar,
            text="+ Add Vocabulary",
            width=160,
            height=40,
            corner_radius=10,
            fg_color=BLUE,
            hover_color="#245FC0",
            command=lambda: add_custom_word(topic)
        ).pack(side="right")

        word_area = ctk.CTkScrollableFrame(
            main_area,
            fg_color=WHITE,
            corner_radius=12,
            scrollbar_button_color="#AAB8CC",
            scrollbar_button_hover_color=BLUE
        )
        word_area.pack(
            fill="both",
            expand=True
        )

        def refresh_words():
            for widget in word_area.winfo_children():
                widget.destroy()

            try:
                words = request_json(
                    "GET",
                    f"{BASE_URL}/projects/{pid}/vocabulary",
                    params={"topic_id": topic_id}
                )
            except Exception as exc:
                messagebox.showerror("Vocabulary", str(exc))
                return

            ctk.CTkLabel(
                word_area,
                text=f"VOCABULARY ({len(words)})",
                font=("Arial", 16, "bold"),
                text_color=NAVY
            ).pack(anchor="w", padx=16, pady=15)

            if not words:
                ctk.CTkLabel(
                    word_area,
                    text="No vocabulary yet. Click Add Vocabulary to get started.",
                    font=("Arial", 13),
                    text_color=TEXT
                ).pack(pady=35)
                return

            for word in words:
                word_row = ctk.CTkFrame(
                    word_area,
                    fg_color="#F4F7FC",
                    corner_radius=10
                )
                word_row.pack(
                    fill="x",
                    padx=12,
                    pady=6
                )

                info = ctk.CTkFrame(
                    word_row,
                    fg_color="transparent"
                )
                info.pack(
                    side="left",
                    fill="both",
                    expand=True,
                    padx=14,
                    pady=10
                )

                ctk.CTkLabel(
                    info,
                    text=word.get("word", ""),
                    font=("Arial", 15, "bold"),
                    text_color=NAVY
                ).pack(anchor="w")

                ctk.CTkLabel(
                    info,
                    text=word.get("meaning", ""),
                    font=("Arial", 13),
                    text_color=TEXT,
                    wraplength=500,
                    justify="left"
                ).pack(anchor="w", pady=(3, 0))

                buttons = ctk.CTkFrame(
                    word_row,
                    fg_color="transparent"
                )
                buttons.pack(side="right", padx=8)

                ctk.CTkButton(
                    buttons,
                    text="Edit",
                    width=58,
                    height=30,
                    command=lambda x=word: edit_custom_word(
                        x,
                        refresh_words
                    )
                ).pack(side="left", padx=3)

                ctk.CTkButton(
                    buttons,
                    text="Delete",
                    width=65,
                    height=30,
                    fg_color=RED,
                    hover_color="#B83232",
                    command=lambda x=word: remove_item(
                        "vocabulary",
                        x,
                        refresh_words
                    )
                ).pack(side="left", padx=3)

        refresh_words()

    # ================= CREATE TOPIC =================

    def create_topic():
        win = ctk.CTkToplevel(app)
        win.title("Create Topic")
        win.geometry("440x300")
        win.grab_set()

        ctk.CTkLabel(
            win,
            text="Create a New Topic",
            font=("Arial", 21, "bold"),
            text_color=NAVY
        ).pack(pady=(22, 15))

        name = ctk.CTkEntry(
            win,
            placeholder_text="Topic name (e.g. Part 1)",
            height=42
        )
        name.pack(fill="x", padx=24, pady=8)

        desc = ctk.CTkTextbox(win, height=85)
        desc.pack(fill="x", padx=24, pady=8)

        def save():
            topic_name = name.get().strip()

            if not topic_name:
                messagebox.showwarning(
                    "Required",
                    "Please enter a topic name."
                )
                return

            try:
                request_json(
                    "POST",
                    f"{BASE_URL}/projects/{pid}/topics",
                    json={
                        "name": topic_name,
                        "description": desc.get("1.0", "end").strip()
                    }
                )

                win.destroy()
                show_topic_grid()

            except Exception as exc:
                messagebox.showerror("Create Topic", str(exc))

        ctk.CTkButton(
            win,
            text="CREATE TOPIC",
            height=40,
            command=save
        ).pack(fill="x", padx=24, pady=12)

    # ================= ADD VOCABULARY =================

    def add_custom_word(topic):
        win = ctk.CTkToplevel(app)
        win.title("Add Vocabulary")
        win.geometry("520x610")
        win.grab_set()

        ctk.CTkLabel(
            win,
            text=f"Add Vocabulary to {topic.get('name', 'Topic')}",
            font=("Arial", 19, "bold"),
            text_color=NAVY
        ).pack(pady=15)

        fields = {}

        for key, label in [
            ("word", "English word"),
            ("phonetic", "Phonetic"),
            ("part_of_speech", "Part of speech"),
            ("meaning", "Meaning"),
            ("example", "Example"),
            ("example_meaning", "Example translation")
        ]:
            ctk.CTkLabel(
                win,
                text=label
            ).pack(anchor="w", padx=22, pady=(5, 0))

            entry = ctk.CTkEntry(win, height=36)
            entry.pack(fill="x", padx=22, pady=3)
            fields[key] = entry

        def save():
            data = {
                key: entry.get().strip()
                for key, entry in fields.items()
            }

            if not data["word"] or not data["meaning"]:
                messagebox.showwarning(
                    "Required",
                    "Word and meaning are required."
                )
                return

            data["project_topic_id"] = topic["id"]

            try:
                request_json(
                    "POST",
                    f"{BASE_URL}/projects/{pid}/vocabulary",
                    json=data
                )

                messagebox.showinfo(
                    "Success",
                    "Vocabulary added successfully!"
                )

                win.destroy()
                show_topic_detail(topic)

            except Exception as exc:
                messagebox.showerror("Add Vocabulary", str(exc))

        ctk.CTkButton(
            win,
            text="SAVE WORD",
            height=40,
            command=save
        ).pack(fill="x", padx=22, pady=12)

    # ================= EDIT VOCABULARY =================

    def edit_custom_word(item, on_saved=None):
        win = ctk.CTkToplevel(app)
        win.title("Edit Vocabulary")
        win.geometry("500x550")
        win.grab_set()

        fields = {}

        for key, label in [
            ("word", "Word"),
            ("phonetic", "Phonetic"),
            ("part_of_speech", "Part of speech"),
            ("meaning", "Meaning"),
            ("example", "Example"),
            ("example_meaning", "Example translation")
        ]:
            ctk.CTkLabel(
                win,
                text=label
            ).pack(anchor="w", padx=20)

            entry = ctk.CTkEntry(win, height=34)
            entry.insert(0, item.get(key) or "")
            entry.pack(fill="x", padx=20, pady=3)
            fields[key] = entry

        def save():
            data = {
                key: entry.get().strip()
                for key, entry in fields.items()
            }

            if not data["word"] or not data["meaning"]:
                messagebox.showwarning(
                    "Required",
                    "Word and meaning are required."
                )
                return

            try:
                request_json(
                    "PUT",
                    f"{BASE_URL}/projects/{pid}/vocabulary/{item['id']}",
                    json=data
                )

                win.destroy()

                if on_saved:
                    on_saved()

            except Exception as exc:
                messagebox.showerror("Edit Vocabulary", str(exc))

        ctk.CTkButton(
            win,
            text="SAVE CHANGES",
            command=save
        ).pack(fill="x", padx=20, pady=12)

    # ================= REMOVE ITEM =================

    def remove_item(kind, item, on_removed=None):
        if not messagebox.askyesno(
            "Confirm",
            "Remove this item from this project?"
        ):
            return

        try:
            request_json(
                "DELETE",
                f"{BASE_URL}/projects/{pid}/{kind}/{item['id']}"
            )

            if on_removed:
                on_removed()
            else:
                show_topic_grid()

        except Exception as exc:
            messagebox.showerror("Remove", str(exc))

    # Show the topic cards first
    show_topic_grid()

        
def show_classes():
    set_active_nav("Classes")
    clear_content()
    display_classes_module(
        content_frame,
        current_user_profile,
        BASE_URL,
        api_headers()
)

# ==================================================

# ==================================================
# 6. MAIN SCREEN
# ==================================================


def show_home():
    global content_frame, header_frame, sidebar_nav_buttons

    clear_window()
    app.configure(fg_color=BACKGROUND)

    # ================= SIDEBAR =================
    sidebar = ctk.CTkFrame(
        app,
        width=250,
        corner_radius=0,
        fg_color=NAVY
    )
    sidebar.pack(side="left", fill="y")
    sidebar.pack_propagate(False)

    # Brand
    logo_area = ctk.CTkFrame(
        sidebar,
        fg_color="transparent"
    )
    logo_area.pack(fill="x", padx=22, pady=(28, 38))

    create_logo(logo_area, 48).pack(
        side="left",
        padx=(0, 12)
    )

    ctk.CTkLabel(
        logo_area,
        text="ENGLISH\nVOCABULARY",
        font=("Arial", 16, "bold"),
        text_color=WHITE,
        justify="left"
    ).pack(side="left")

    ctk.CTkLabel(
        sidebar,
        text="LEARNING MENU",
        font=("Arial", 10, "bold"),
        text_color="#94A3B8"
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 12)
    )

    # Các chức năng cũ được giữ nguyên.
    menu_items = [
        ("Dashboard", "⌂", show_dashboard),
        ("Vocabulary", "▤", show_topics),
        ("My Projects", "▣", show_projects),
        ("Classes", "♧", show_classes),
        ("Flashcards", "▱", show_flashcards),
        ("Quiz", "✓", show_quiz_menu),
        ("Review", "↻", show_review),
        ("Statistics", "▥", show_statistics)
    ]

    sidebar_nav_buttons = {}

    for name, symbol, page_function in menu_items:

        button = ctk.CTkButton(
            sidebar,
            text=f"{symbol}     {name}",
            width=214,
            height=45,
            corner_radius=10,
            anchor="w",
            fg_color="transparent",
            hover_color=NAVY_LIGHT,
            text_color="#E2E8F0",
            font=("Arial", 13, "bold"),
            command=lambda page=name, action=page_function:
                navigate_to(page, action)
        )

        button.pack(
            fill="x",
            padx=17,
            pady=3
        )

        sidebar_nav_buttons[name] = button

    # Đường phân cách phía dưới menu
    ctk.CTkFrame(
        sidebar,
        height=1,
        fg_color="#344B6B"
    ).pack(
        fill="x",
        padx=20,
        pady=(18, 12),
        side="bottom"
    )

    # Logout
    ctk.CTkButton(
        sidebar,
        text="↪     LOG OUT",
        width=214,
        height=43,
        corner_radius=10,
        fg_color="#B93845",
        hover_color="#9F2F3B",
        text_color=WHITE,
        font=("Arial", 12, "bold"),
        command=logout
    ).pack(
        side="bottom",
        fill="x",
        padx=17,
        pady=(0, 22)
    )


# ================= MAIN CONTENT =================

    main_area = ctk.CTkFrame(
        app,
        corner_radius=0,
        fg_color=BACKGROUND
    )

    main_area.pack(
        side="right",
        fill="both",
        expand=True
    )

    # Chia Main Area thành 2 hàng cố định
    main_area.grid_rowconfigure(0, weight=0)
    main_area.grid_rowconfigure(1, weight=1)
    main_area.grid_columnconfigure(0, weight=1)

    # Header luôn nằm ở hàng trên
    header_frame = ctk.CTkFrame(
        main_area,
        corner_radius=0,
        fg_color=BACKGROUND,
        height=1
    )

    header_frame.grid_propagate(True)

    header_frame.grid(
        row=0,
        column=0,
        sticky="ew"
    )

    # Nội dung nằm bên dưới và có thể cuộn
    content_frame = ctk.CTkScrollableFrame(
        main_area,
        corner_radius=0,
        fg_color=BACKGROUND,
        scrollbar_button_color="#AAB8CC",
        scrollbar_button_hover_color=BLUE
    )

    content_frame.grid(
        row=1,
        column=0,
        sticky="nsew"
    )

    set_active_nav("Dashboard")
    show_dashboard()

def navigate_to(page_name, page_function):
    """Highlight the selected menu item and open its existing page."""
    set_active_nav(page_name)
    page_function()


def set_active_nav(page_name):
    """Update the selected sidebar button."""
    for name, button in sidebar_nav_buttons.items():

        is_active = name == page_name

        button.configure(
            fg_color=BLUE if is_active else "transparent",
            hover_color=BLUE_HOVER if is_active else NAVY_LIGHT,
            text_color=WHITE if is_active else "#E2E8F0"
        )

# ==================================================
# 7. DASHBOARD
# ==================================================

def show_dashboard():
    set_active_nav("Dashboard")
    clear_content()
    # Dashboard sử dụng header riêng bên trong vùng nội dung
    if header_frame is not None:
        header_frame.pack_forget()

    # ==================================================
    # 1. HEADER
    # ==================================================
    header = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    header.pack(fill="x", padx=35, pady=(28, 22))

    header.grid_columnconfigure(0, weight=1)

    header_left = ctk.CTkFrame(
        header,
        fg_color="transparent"
    )
    header_left.grid(row=0, column=0, sticky="w")

    display_name = (
        current_user_profile.get("full_name")
        or current_user_profile.get("email", "Learner").split("@")[0]
    )

    ctk.CTkLabel(
        header_left,
        text=f"Good to see you, {display_name}!",
        font=("Arial", 29, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        header_left,
        text="Build your English vocabulary one day at a time.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(anchor="w", pady=(6, 0))


    # ACCOUNT PROFILE BUTTON
    profile_badge = ctk.CTkFrame(
        header,
        fg_color=WHITE,
        corner_radius=14,
        border_width=1,
        border_color="#E2E8F0",
        cursor="hand2"
    )
    profile_badge.grid(
        row=0,
        column=1,
        sticky="e",
        padx=(15, 0)
    )

    create_account_avatar(profile_badge, 46).pack(
        side="left",
        padx=(10, 9),
        pady=9
    )

    ctk.CTkLabel(
        profile_badge,
        text=display_name,
        font=("Arial", 13, "bold"),
        text_color=NAVY
    ).pack(side="left", padx=(0, 8))

    ctk.CTkLabel(
        profile_badge,
        text="▼",
        font=("Segoe UI Symbol", 11),
        text_color=MUTED
    ).pack(side="left", padx=(0, 12))

    # Nhấn vào bất kỳ vị trí nào trên ô tài khoản để mở hồ sơ.
    profile_badge.bind(
        "<Button-1>",
        lambda event: open_account_profile()
    )

    for widget in profile_badge.winfo_children():
        widget.bind(
            "<Button-1>",
            lambda event: open_account_profile()
        )

    # ==================================================
    # 2. LOAD DASHBOARD DATA ASYNCHRONOUSLY
    # ==================================================

    total_words = 0
    due_words = 0
    dashboard_words = []

    dashboard_generation = page_generation

    # ==================================================
    # 3. STATISTICS CARDS
    # ==================================================
    metrics_section = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    metrics_section.pack(
        fill="x",
        padx=30,
        pady=(0, 22)
    )

    for column in range(3):
        metrics_section.grid_columnconfigure(column, weight=1)

    metric_data = [
        {
            "title": "MY VOCABULARY",
            "value": "...",
            "description": "Words available to study",
            "color": BLUE,
            "symbol": "A"
        },
        {
            "title": "DUE FOR REVIEW",
            "value": "...",
            "description": "Words ready for revision",
            "color": GREEN,
            "symbol": "↻"
        },
        {
            "title": "STUDY MODES",
            "value": "3",
            "description": "Flashcards, Quiz and Review",
            "color": "#D97706",
            "symbol": "✓"
        }
    ]
    metric_value_labels = []

    for column, item in enumerate(metric_data):

        card = ctk.CTkFrame(
            metrics_section,
            fg_color=WHITE,
            corner_radius=16,
            border_width=1,
            border_color="#E8EDF4",
            height=135
        )

        card.grid(
            row=0,
            column=column,
            sticky="nsew",
            padx=7,
            pady=4
        )
        card.grid_propagate(False)

        top_row = ctk.CTkFrame(
            card,
            fg_color="transparent"
        )
        top_row.pack(
            fill="x",
            padx=18,
            pady=(16, 4)
        )

        ctk.CTkLabel(
            top_row,
            text=item["title"],
            font=("Arial", 11, "bold"),
            text_color=MUTED
        ).pack(side="left")

        icon_box = ctk.CTkFrame(
            top_row,
            width=30,
            height=30,
            corner_radius=9,
            fg_color="#EFF6FF"
        )
        icon_box.pack(side="right")
        icon_box.pack_propagate(False)

        ctk.CTkLabel(
            icon_box,
            text=item["symbol"],
            font=("Arial", 15, "bold"),
            text_color=item["color"]
        ).place(relx=0.5, rely=0.5, anchor="center")

        value_label = ctk.CTkLabel(
            card,
            text=item["value"],
            font=("Arial", 29, "bold"),
            text_color=item["color"]
        )

        value_label.pack(
            anchor="w",
            padx=18,
            pady=(0, 1)
        )

        metric_value_labels.append(value_label)
        ctk.CTkLabel(
            card,
            text=item["description"],
            font=("Arial", 11),
            text_color=MUTED
        ).pack(anchor="w", padx=18)

    # ==================================================
    # 4. QUICK STUDY BANNER
    # ==================================================
    banner = ctk.CTkFrame(
        content_frame,
        fg_color=NAVY,
        corner_radius=18,
        height=190
    )
    banner.pack(
        fill="x",
        padx=37,
        pady=(0, 25)
    )
    banner.pack_propagate(False)

    banner_content = ctk.CTkFrame(
        banner,
        fg_color="transparent"
    )
    banner_content.pack(
        side="left",
        fill="both",
        expand=True,
        padx=26,
        pady=20
    )

    ctk.CTkLabel(
        banner_content,
        text="READY TO LEARN SOMETHING NEW?",
        font=("Arial", 10, "bold"),
        text_color="#93C5FD"
    ).pack(anchor="w")

    ctk.CTkLabel(
        banner_content,
        text="Make today a productive learning day.",
        font=("Arial", 21, "bold"),
        text_color=WHITE
    ).pack(anchor="w", pady=(9, 5))

    ctk.CTkLabel(
        banner_content,
        text="Practice your vocabulary and strengthen your memory.",
        font=("Arial", 12),
        text_color="#D7E2F2"
    ).pack(anchor="w")

    ctk.CTkButton(
        banner_content,
        text="START STUDYING   →",
        width=185,
        height=39,
        corner_radius=9,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        font=("Arial", 11, "bold"),
        command=show_flashcards
    ).pack(anchor="w", pady=(15, 0))

    # ==================================================
    # 5. LEARNING TOOLS
    # ==================================================
    tools_header = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    tools_header.pack(
        fill="x",
        padx=37,
        pady=(0, 12)
    )

    ctk.CTkLabel(
        tools_header,
        text="Your learning tools",
        font=("Arial", 21, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        tools_header,
        text="Choose a learning activity to continue.",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(anchor="w", pady=(3, 0))

    tools_area = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    tools_area.pack(
        fill="x",
        padx=30,
        pady=(0, 24)
    )

    tools_area.grid_columnconfigure(0, weight=1)
    tools_area.grid_columnconfigure(1, weight=1)

    features = [
                (
            "Vocabulary library",
            "Explore topics and discover vocabulary by learning themes.",
            show_topics,
            "EXPLORE TOPICS",
            "01"
        ),
        (
            "Flashcards",
            "Flip cards to remember English words and meanings.",
            show_flashcards,
            "STUDY NOW",
            "02"
        ),
        (
            "Quiz practice",
            "Test your vocabulary with multiple-choice questions.",
            start_quiz,
            "START QUIZ",
            "03"
        ),
        (
            "Learn mode",
            "Recall English words from their Vietnamese meanings.",
            start_learn_mode,
            "START LEARNING",
            "04"
        ),
        (
            "Spaced repetition",
            "Review words scheduled for practice.",
            show_review,
            "REVIEW NOW",
            "05"
        ),
        (
            "Learning statistics",
            "Track your learning progress and results.",
            show_statistics,
            "VIEW REPORT",
            "06"
        )
    ]

    for index, (title, description, command, button_text, number) in enumerate(features):

        row_index = index // 2
        column_index = index % 2

        card = ctk.CTkFrame(
            tools_area,
            fg_color=WHITE,
            corner_radius=15,
            border_width=1,
            border_color="#E8EDF4",
            height=125
        )

        card.grid(
            row=row_index,
            column=column_index,
            sticky="nsew",
            padx=7,
            pady=7
        )
        card.grid_propagate(False)

        number_box = ctk.CTkFrame(
            card,
            width=39,
            height=39,
            corner_radius=11,
            fg_color="#EFF6FF"
        )
        number_box.pack(
            side="left",
            padx=(15, 11),
            pady=16
        )
        number_box.pack_propagate(False)

        ctk.CTkLabel(
            number_box,
            text=number,
            font=("Arial", 12, "bold"),
            text_color=BLUE
        ).place(relx=0.5, rely=0.5, anchor="center")

        text_area = ctk.CTkFrame(
            card,
            fg_color="transparent"
        )
        text_area.pack(
            side="left",
            fill="both",
            expand=True,
            pady=15
        )

        ctk.CTkLabel(
            text_area,
            text=title,
            font=("Arial", 14, "bold"),
            text_color=NAVY
        ).pack(anchor="w")

        ctk.CTkLabel(
            text_area,
            text=description,
            font=("Arial", 10),
            text_color=MUTED,
            justify="left",
            wraplength=260
        ).pack(anchor="w", pady=(5, 0))

        ctk.CTkButton(
            card,
            text=button_text,
            width=112,
            height=34,
            corner_radius=8,
            fg_color="#EFF6FF",
            hover_color="#DBEAFE",
            text_color=BLUE,
            font=("Arial", 10, "bold"),
            command=command
        ).pack(
            side="right",
            padx=13,
            pady=15
        )

    # ==================================================
    # 6. RECENT VOCABULARY
    # ==================================================
    recent_header = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    recent_header.pack(
        fill="x",
        padx=37,
        pady=(0, 10)
    )

    ctk.CTkLabel(
        recent_header,
        text="Recently available words",
        font=("Arial", 21, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        recent_header,
        text="A quick look at your vocabulary library.",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(anchor="w", pady=(3, 0))

    preview = ctk.CTkFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=15,
        border_width=1,
        border_color="#E8EDF4"
    )
    preview.pack(
        fill="x",
        padx=37,
        pady=(0, 30)
    )
    def render_dashboard_words(words):

        for widget in preview.winfo_children():
            widget.destroy()

        if not words:
            ctk.CTkLabel(
                preview,
                text="No words to display yet.",
                font=("Arial", 12),
                text_color=MUTED
            ).pack(
                anchor="w",
                padx=20,
                pady=22
            )
            return

        for index, item in enumerate(words[:5]):

            row = ctk.CTkFrame(
                preview,
                fg_color="transparent",
                height=58
            )

            row.pack(
                fill="x",
                padx=16,
                pady=3
            )

            row.pack_propagate(False)

            ctk.CTkLabel(
                row,
                text=str(item.get("word", "Unknown")),
                font=("Arial", 13, "bold"),
                text_color=BLUE,
                width=170,
                anchor="w"
            ).pack(side="left", padx=(5, 12))

            ctk.CTkLabel(
                row,
                text=str(item.get("meaning", "No meaning")),
                font=("Arial", 11),
                text_color=TEXT,
                anchor="w",
                justify="left",
                wraplength=600
            ).pack(
                side="left",
                fill="x",
                expand=True
            )

            if index < min(len(words), 5) - 1:
                ctk.CTkFrame(
                    preview,
                    height=1,
                    fg_color="#EDF1F6"
                ).pack(fill="x", padx=18)

    # Hiện trạng thái chờ, không chặn giao diện.
    ctk.CTkLabel(
        preview,
        text="Loading your vocabulary...",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(
        anchor="w",
        padx=20,
        pady=22
    )

    def load_dashboard_data():

        words = []
        total = 0
        due = 0

        try:
            response = api_get(
                f"{BASE_URL}/vocabulary/",
                params={"skip": 0, "limit": 1000},
                headers=api_headers(),
                timeout=12
            )

            response.raise_for_status()
            words = extract_list(response.json())

        except Exception as exc:
            print("Dashboard vocabulary error:", exc)

        try:
            response = api_get(
                f"{BASE_URL}/review/progress-count",
                headers=api_headers(),
                timeout=12
            )

            response.raise_for_status()
            total = int(
                response.json().get("total_started", 0)
            )

        except Exception as exc:
            print("Dashboard progress error:", exc)

        try:
            response = api_get(
                f"{BASE_URL}/review/due",
                headers=api_headers(),
                timeout=12
            )

            response.raise_for_status()
            due = len(extract_list(response.json()))

        except Exception as exc:
            print("Dashboard review error:", exc)

        return {
            "words": words,
            "total": total,
            "due": due
        }

    def display_dashboard_data(data):

        if dashboard_generation != page_generation:
            return

        metric_value_labels[0].configure(
            text=str(data["total"])
        )

        metric_value_labels[1].configure(
            text=str(data["due"])
        )

        render_dashboard_words(data["words"])

    run_in_background(
        load_dashboard_data,
        display_dashboard_data,
        lambda exc: print("Dashboard loading error:", exc)
    )


def get_account_avatar_path():
    """Đường dẫn ảnh đại diện riêng của tài khoản hiện tại."""
    account_id = current_user_profile.get("id") or current_user_key()
    safe_id = str(account_id).replace("@", "_").replace(".", "_")

    avatar_folder = Path(__file__).parent / "user_avatars"
    avatar_folder.mkdir(exist_ok=True)

    return avatar_folder / f"user_{safe_id}.png"


def create_account_avatar(parent, size=46):
    """Hiển thị ảnh đại diện; nếu chưa có ảnh thì hiển thị logo EV."""
    avatar_path = get_account_avatar_path()

    if avatar_path.exists():
        try:
            image = Image.open(avatar_path).convert("RGB")
            avatar_image = ctk.CTkImage(
                light_image=image,
                dark_image=image,
                size=(size, size)
            )

            label = ctk.CTkLabel(
                parent,
                text="",
                image=avatar_image,
                width=size,
                height=size
            )
            label.image = avatar_image
            return label

        except Exception as exc:
            print("Avatar loading error:", exc)

    return create_logo(parent, size)


def open_account_profile():
    """Hiển thị hồ sơ của tài khoản đang đăng nhập."""

    profile = current_user_profile or {}

    full_name = (
        profile.get("full_name")
        or profile.get("email", "Learner").split("@")[0]
    )
    email = profile.get("email", "No email available")
    user_id = profile.get("id", "Not available")
    role = str(profile.get("role", "user")).title()
    status = (
        "Active"
        if profile.get("is_active", True)
        else "Inactive"
    )

    initials = "".join(
        part[0] for part in full_name.split()[:2]
    ).upper() or "EV"

    profile_window = ctk.CTkToplevel(app)
    profile_window.title("My Account")
    profile_window.resizable(False, False)
    profile_window.configure(fg_color=BACKGROUND)
    profile_window.transient(app)
    profile_window.grab_set()

    profile_window.update_idletasks()

    window_width = 560
    window_height = 680

    screen_width = profile_window.winfo_screenwidth()
    screen_height = profile_window.winfo_screenheight()

    x = (screen_width - window_width) // 2
    y = max(0, (screen_height - window_height) // 2)

    profile_window.geometry(
        f"{window_width}x{window_height}+{x}+{y}"
    )
    # HEADER
    header = ctk.CTkFrame(
        profile_window,
        fg_color=NAVY,
        corner_radius=0,
        height=175
    )
    header.pack(fill="x")
    header.pack_propagate(False)

    ctk.CTkLabel(
        header,
        text="MY ACCOUNT",
        font=("Arial", 12, "bold"),
        text_color="#BFDBFE"
    ).pack(pady=(20, 8))

    avatar_widget = create_account_avatar(header, 76)
    avatar_widget.pack(pady=(0, 0))

    ctk.CTkLabel(
        header,
        text=full_name,
        font=("Arial", 19, "bold"),
        text_color=WHITE
    ).pack(pady=(7, 0))

    # PROFILE INFORMATION
    body = ctk.CTkScrollableFrame(
    profile_window,
    fg_color=WHITE,
    corner_radius=16,
    scrollbar_button_color="#AAB8CC",
    scrollbar_button_hover_color=BLUE
    )
    body.pack(
        fill="both",
        expand=True,
        padx=25,
        pady=20
    )
    ctk.CTkLabel(
        body,
        text="Personal information",
        font=("Arial", 18, "bold"),
        text_color=NAVY
    ).pack(anchor="w", padx=22, pady=(20, 12))

    def info_row(title, value):
        row = ctk.CTkFrame(
            body,
            fg_color="#F8FAFC",
            corner_radius=10
        )
        row.pack(fill="x", padx=20, pady=5)

        ctk.CTkLabel(
            row,
            text=title,
            font=("Arial", 11, "bold"),
            text_color=MUTED
        ).pack(anchor="w", padx=14, pady=(9, 1))

        ctk.CTkLabel(
            row,
            text=str(value),
            font=("Arial", 13),
            text_color=TEXT
        ).pack(anchor="w", padx=14, pady=(1, 9))

    def edit_profile_name():
        dialog = ctk.CTkInputDialog(
            text="Enter your new full name:",
            title="Edit profile"
        )
        new_name = dialog.get_input()

        if not new_name:
            return

        new_name = new_name.strip()

        if len(new_name) < 2 or len(new_name) > 100:
            messagebox.showwarning(
                "Invalid name",
                "Name must contain 2 to 100 characters."
            )
            return

        try:
            response = api_put(
                f"{BASE_URL}/auth/me",
                json={"full_name": new_name},
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()

            current_user_profile.update(response.json())

            messagebox.showinfo(
                "Success",
                "Your profile name has been updated."
            )

            profile_window.destroy()
            show_dashboard()

        except requests.exceptions.RequestException as exc:
            messagebox.showerror(
                "Update profile error",
                str(exc)
            )

    def choose_profile_avatar():
        image_path = filedialog.askopenfilename(
            title="Choose profile picture",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.webp"),
                ("All files", "*.*")
            ]
        )

        if not image_path:
            return

        try:
            image = Image.open(image_path).convert("RGB")
            image.save(
                get_account_avatar_path(),
                format="PNG"
            )

            messagebox.showinfo(
                "Success",
                "Your profile picture has been updated."
            )

            profile_window.destroy()
            show_dashboard()

        except Exception as exc:
            messagebox.showerror(
                "Avatar error",
                str(exc)
            )

    info_row("FULL NAME", full_name)
    info_row("EMAIL ADDRESS", email)
    info_row("ACCOUNT ID", user_id)
    info_row("ACCOUNT ROLE", role)
    info_row("ACCOUNT STATUS", status)

    created_at = profile.get("created_at", "Not available")

    if created_at and created_at != "Not available":
        try:
            created_at = str(created_at).replace("T", " ")[:19]
        except Exception:
            pass

    info_row("JOINED DATE", created_at)

    ctk.CTkButton(
        body,
        text="✏  EDIT FULL NAME",
        height=38,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        command=edit_profile_name
    ).pack(fill="x", padx=20, pady=(12, 5))

    ctk.CTkButton(
        body,
        text="📷  CHANGE PROFILE PICTURE",
        height=38,
        fg_color="#E8F0FE",
        hover_color="#D6E4FF",
        text_color=NAVY,
        command=choose_profile_avatar
    ).pack(fill="x", padx=20, pady=(5, 10))

    # ACTIONS
    actions = ctk.CTkFrame(
        body,
        fg_color="transparent"
    )
    actions.pack(fill="x", padx=20, pady=(18, 18))

    ctk.CTkButton(
        actions,
        text="CLOSE",
        height=40,
        fg_color="#E2E8F0",
        hover_color="#CBD5E1",
        text_color=NAVY,
        command=profile_window.destroy
    ).pack(side="left", expand=True, fill="x", padx=(0, 6))

    ctk.CTkButton(
        actions,
        text="LOG OUT",
        height=40,
        fg_color=RED,
        hover_color="#B91C1C",
        command=lambda: (
            profile_window.destroy(),
            logout()
        )
    ).pack(side="left", expand=True, fill="x", padx=(6, 0))

# ==================================================
# 8. VOCABULARY
# ==================================================


def load_vocabulary():
    set_active_nav("Vocabulary")
    clear_content()

    global vocabulary_topic_map
    global vocabulary_topic_select
    global vocabulary_search_after

    vocabulary_search_after = None
    vocabulary_topic_select = None

    # =====================================
    # LOAD TOPICS
    # =====================================

    try:
        response = api_get(
            f"{BASE_URL}/topics/",
            headers=api_headers(),
            timeout=12
        )
        response.raise_for_status()
        topics = response.json() or []

        vocabulary_topic_map = {
            topic.get("name", "Topic"): topic.get("id")
            for topic in topics
            if topic.get("id") is not None
        }

    except Exception as exc:
        messagebox.showerror(
            "Vocabulary",
            f"Could not load topics: {exc}"
        )
        return

    # =====================================
    # HEADER
    # =====================================

    header = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    header.pack(fill="x", padx=35, pady=(30, 8))

    ctk.CTkButton(
        header,
        text="← Back to Dashboard",
        width=185,
        height=38,
        corner_radius=9,
        fg_color=WHITE,
        hover_color="#E8EEF7",
        text_color=NAVY,
        border_width=1,
        border_color="#DCE4EF",
        command=show_dashboard
    ).pack(anchor="w", pady=(0, 22))

    ctk.CTkLabel(
        header,
        text="Vocabulary Library",
        font=("Arial", 32, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        header,
        text="Explore topics and build your English vocabulary.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(anchor="w", pady=(6, 0))

    # =====================================
    # TOPIC SECTION
    # =====================================

    section = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    section.pack(fill="x", padx=35, pady=(28, 12))

    ctk.CTkLabel(
        section,
        text="Explore Topics",
        font=("Arial", 20, "bold"),
        text_color=NAVY
    ).pack(side="left")

    ctk.CTkLabel(
        section,
        text=f"{len(topics)} learning topics",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(side="right")

    # =====================================
    # TOPIC GRID
    # =====================================

    topic_area = ctk.CTkScrollableFrame(
        content_frame,
        fg_color="transparent",
        scrollbar_button_color="#B8C6D8",
        scrollbar_button_hover_color=BLUE,
        height=max(450, app.winfo_height() - 400)
    )
    topic_area.pack(
        fill="both",
        expand=True,
        padx=27,
        pady=(0, 20)
    )

    for column in range(3):
        topic_area.grid_columnconfigure(
            column,
            weight=1,
            uniform="topic_cards"
        )

    topic_icons = {
        "business": "💼",
        "airport": "✈️",
        "education": "🎓",
        "technology": "💻",
        "information technology": "🖥️",
        "programming": "⌨️",
        "health": "🏥",
        "food": "🍽️",
        "travel": "🌍",
        "hotel": "🏨",
        "finance": "💰",
        "marketing": "📈",
        "management": "📊",
        "environment": "🌱",
        "nature": "🌿",
        "family": "👨‍👩‍👧",
        "communication": "💬",
        "culture": "🎭",
        "science": "🔬",
        "university": "🏫",
        "ielts": "📝",
        "toeic": "📚",
        "transportation": "🚆",
        "shopping": "🛍️",
        "daily english": "☀️",
        "social interaction": "🤝",
        "office": "🏢",
        "academic english": "📖",
        "cybersecurity": "🔐"
    }

    for index, topic in enumerate(topics):
        name = topic.get("name", "Untitled Topic")
        icon = topic_icons.get(name.lower(), "📘")

        row = index // 3
        column = index % 3

        card = ctk.CTkFrame(
            topic_area,
            fg_color=WHITE,
            corner_radius=17,
            border_width=1,
            border_color="#E2E8F0",
            height=205
        )
        card.grid(
            row=row,
            column=column,
            sticky="nsew",
            padx=9,
            pady=9
        )
        card.grid_propagate(False)
        card.grid_columnconfigure(0, weight=1)

        # Icon background
        icon_box = ctk.CTkFrame(
            card,
            width=54,
            height=54,
            corner_radius=14,
            fg_color="#EDF4FF"
        )
        icon_box.pack(
            anchor="w",
            padx=17,
            pady=(17, 10)
        )
        icon_box.pack_propagate(False)

        ctk.CTkLabel(
            icon_box,
            text=icon,
            font=("Arial", 25)
        ).place(relx=0.5, rely=0.5, anchor="center")

        # Topic name
        ctk.CTkLabel(
            card,
            text=name,
            font=("Arial", 16, "bold"),
            text_color=NAVY,
            anchor="w"
        ).pack(
            fill="x",
            padx=17,
            pady=(2, 3)
        )

        ctk.CTkLabel(
            card,
            text="Explore vocabulary and practice",
            font=("Arial", 11),
            text_color=MUTED,
            anchor="w"
        ).pack(
            fill="x",
            padx=17
        )

        ctk.CTkButton(
            card,
            text="Explore Topic  →",
            height=35,
            corner_radius=9,
            fg_color="#EDF4FF",
            hover_color="#DCEAFF",
            text_color=BLUE,
            font=("Arial", 12, "bold"),
            command=lambda n=name: open_vocabulary_topic(n)
        ).pack(
            fill="x",
            padx=16,
            pady=(12, 14)
        )


def open_vocabulary_topic(topic_name):
    global search_entry
    global vocabulary_frame
    global vocabulary_topic_select
    global vocabulary_search_after

    clear_content()

    vocabulary_search_after = None

    # =====================================
    # HEADER
    # =====================================

    header = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    header.pack(fill="x", padx=35, pady=(22, 10))

    ctk.CTkButton(
        header,
        text="← Back to Topics",
        width=165,
        height=38,
        corner_radius=9,
        fg_color=WHITE,
        hover_color="#E8EEF7",
        text_color=NAVY,
        border_width=1,
        border_color="#DCE4EF",
        command=load_vocabulary
    ).pack(anchor="w", pady=(0, 20))

    topic_icons = {
        "business": "💼",
        "airport": "✈️",
        "education": "🎓",
        "technology": "💻",
        "health": "🏥",
        "travel": "🌍",
        "hotel": "🏨",
        "finance": "💰",
        "marketing": "📈",
        "science": "🔬",
        "programming": "⌨️",
        "food & drink": "🍽️"
    }

    icon = topic_icons.get(topic_name.lower(), "📘")

    ctk.CTkLabel(
        header,
        text=f"{icon}  {topic_name}",
        font=("Arial", 29, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        header,
        text="Learn new words, review meanings and practice your English.",
        font=("Arial", 13),
        text_color=MUTED
    ).pack(anchor="w", pady=(6, 0))

    # =====================================
    # STUDY ACTIONS
    # =====================================

    actions = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    actions.pack(fill="x", padx=35, pady=(18, 12))

    ctk.CTkButton(
        actions,
        text="📚  Study Flashcards",
        height=42,
        corner_radius=10,
        fg_color=BLUE,
        hover_color="#174FC4",
        font=("Arial", 12, "bold"),
        command=show_flashcards
    ).pack(side="left", padx=(0, 10))

    ctk.CTkButton(
        actions,
        text="🧠  Practice Quiz",
        height=42,
        corner_radius=10,
        fg_color="#EAF5EF",
        hover_color="#D7EDE0",
        text_color="#16804A",
        font=("Arial", 12, "bold"),
        command=show_quiz_menu
    ).pack(side="left")

    # =====================================
    # SEARCH AND FILTER
    # =====================================

    toolbar = ctk.CTkFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=13,
        border_width=1,
        border_color="#E2E8F0"
    )
    toolbar.pack(fill="x", padx=35, pady=8)

    toolbar.grid_columnconfigure(1, weight=1)

    ctk.CTkLabel(
        toolbar,
        text="TOPIC",
        font=("Arial", 10, "bold"),
        text_color=MUTED
    ).grid(
        row=0,
        column=0,
        sticky="w",
        padx=(15, 8),
        pady=(10, 2)
    )

    ctk.CTkLabel(
        toolbar,
        text="SEARCH WORDS",
        font=("Arial", 10, "bold"),
        text_color=MUTED
    ).grid(
        row=0,
        column=1,
        sticky="w",
        padx=8,
        pady=(10, 2)
    )

    vocabulary_topic_select = ctk.CTkOptionMenu(
        toolbar,
        values=["All topics"] + list(vocabulary_topic_map.keys()),
        width=175,
        height=40,
        corner_radius=8,
        fg_color=BLUE,
        button_color=BLUE,
        button_hover_color="#174FC4",
        command=lambda _choice: fetch_vocabulary(
            search_entry.get().strip()
        )
    )

    vocabulary_topic_select.set(topic_name)
    vocabulary_topic_select.grid(
        row=1,
        column=0,
        padx=(15, 8),
        pady=(3, 13)
    )

    search_entry = ctk.CTkEntry(
        toolbar,
        height=40,
        corner_radius=8,
        placeholder_text="Search an English word...",
        font=("Arial", 13)
    )
    search_entry.grid(
        row=1,
        column=1,
        sticky="ew",
        padx=8,
        pady=(3, 13)
    )

    search_entry.bind(
        "<Return>",
        lambda event: search_vocabulary()
    )

    search_entry.bind(
        "<KeyRelease>",
        lambda event: schedule_vocabulary_search()
    )

    ctk.CTkButton(
        toolbar,
        text="Search",
        width=90,
        height=40,
        corner_radius=8,
        command=search_vocabulary
    ).grid(
        row=1,
        column=2,
        padx=(5, 15),
        pady=(3, 13)
    )

    # =====================================
    # WORD LIST
    # =====================================

    ctk.CTkLabel(
        content_frame,
        text="Vocabulary Collection",
        font=("Arial", 18, "bold"),
        text_color=NAVY
    ).pack(
        anchor="w",
        padx=38,
        pady=(15, 5)
    )

    vocabulary_frame = ctk.CTkScrollableFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=14,
        border_width=1,
        border_color="#E2E8F0",
        scrollbar_button_color="#AAB8CC",
        scrollbar_button_hover_color=BLUE
    )
    vocabulary_frame.pack(
        fill="both",
        expand=True,
        padx=35,
        pady=(5, 18)
    )

    # Tải từ thuộc topic đang chọn.
    fetch_vocabulary()

def schedule_vocabulary_search():
    """Debounce tim kiem khi go: tranh goi API qua nhanh."""
    global vocabulary_search_after
    if vocabulary_search_after is not None:
        try:
            app.after_cancel(vocabulary_search_after)
        except Exception:
            pass
    vocabulary_search_after = app.after(250, search_vocabulary)


def fetch_vocabulary(keyword=""):
    for widget in vocabulary_frame.winfo_children():
        widget.destroy()
    try:
        # Chỉ tải 100 từ mỗi lần để tránh làm giao diện bị đơ.
        page_size = 100

        selected_topic = (
            vocabulary_topic_select.get()
            if vocabulary_topic_select is not None
            else "All topics"
        )

        params = {
            "q": keyword,
            "skip": 0,
            "limit": page_size
        }

        if selected_topic in vocabulary_topic_map:
            params["topic_id"] = vocabulary_topic_map[selected_topic]

        print("Loading vocabulary:", params)

        response = api_get(
            f"{BASE_URL}/vocabulary/",
            params=params,
            headers=api_headers(),
            timeout=30
        )

        if response.status_code == 401:
            messagebox.showerror(
                "Session expired",
                "Please log in again."
            )
            logout()
            return

        response.raise_for_status()

        words = extract_list(response.json())

        print("Total words received:", len(words))
        if not words:
            ctk.CTkLabel(vocabulary_frame, text="No vocabulary found.", font=("Arial", 17), text_color=MUTED).pack(pady=30)
            return
        vocabulary_frame.grid_columnconfigure(0, weight=1, uniform="vocab")
        vocabulary_frame.grid_columnconfigure(1, weight=1, uniform="vocab")
        favorites = get_favorites()
        for index, item in enumerate(words):
            word_id = item.get("id")
            word = item.get("word", "Unknown")
            meaning = item.get("meaning", "No meaning")
            phonetic = item.get("phonetic") or ""
            part = item.get("part_of_speech") or ""
            example = item.get("example") or ""
            example_meaning = item.get("example_meaning") or ""
            card = ctk.CTkFrame(vocabulary_frame, corner_radius=14, fg_color="#F3F6FC", border_width=1, border_color="#E1EAF5")
            card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=8, pady=8)
            card.grid_columnconfigure(0, weight=1)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 2))
            ctk.CTkLabel(top, text=word, font=("Arial", 21, "bold"), text_color=BLUE).pack(side="left", anchor="w")  
            is_favorite = word_id in favorites
            create_favorite_button(
                top,
                item,
                refresh=lambda: fetch_vocabulary(keyword)
            ).pack(side="right")
            ctk.CTkLabel(card, text=f"{phonetic}    {part}", font=("Arial", 12), text_color=MUTED).grid(row=1, column=0, sticky="w", padx=14, pady=2)
            ctk.CTkLabel(card, text=meaning, font=("Arial", 15), text_color=TEXT, wraplength=420, justify="left").grid(row=2, column=0, sticky="w", padx=14, pady=5)
            if example:
                ctk.CTkLabel(card, text="Example: " + example, font=("Arial", 12), text_color="#526174", wraplength=420, justify="left").grid(row=3, column=0, sticky="w", padx=14, pady=3)
            if example_meaning:
                ctk.CTkLabel(card, text="Translation: " + example_meaning, font=("Arial", 12), text_color=MUTED, wraplength=420, justify="left").grid(row=4, column=0, sticky="w", padx=14, pady=(3, 12))
            if current_user_profile.get("role") == "admin":
                controls = ctk.CTkFrame(card, fg_color="transparent")
                controls.grid(row=5, column=0, sticky="e", padx=10, pady=(2, 8))
                ctk.CTkButton(controls, text="Edit", width=65, command=lambda x=item: global_word_editor(x)).pack(side="left", padx=3)
                ctk.CTkButton(controls, text="Delete", width=65, fg_color=RED, command=lambda x=item: delete_global_word(x)).pack(side="left", padx=3)
    except requests.exceptions.RequestException as e:
        messagebox.showerror("Vocabulary Error", str(e))
    except Exception as e:
        messagebox.showerror("Error", str(e))

def search_vocabulary():
    keyword = search_entry.get().strip()
    fetch_vocabulary(keyword)


# ==================================================
# 9. FLASHCARDS
# ==================================================


def show_flashcards():
    set_active_nav("Flashcards")

    global flashcard_words, flashcard_index, flashcard_flipped

    clear_content()
    flashcard_index = 0
    flashcard_flipped = False

    # =====================================
    # DESIGN COLORS
    # =====================================
    BG = "#F7F8FC"
    WHITE = "#FFFFFF"
    NAVY = "#202B45"
    MUTED = "#8992A5"
    PRIMARY = "#536FE8"
    PRIMARY_HOVER = "#405BD0"
    LIGHT_BLUE = "#EEF1FF"
    BORDER = "#E7EAF0"
    SOFT_BG = "#F8F9FC"

    # =====================================
    # FIXED HEADER - ALWAYS AT TOP
    # =====================================
    header_frame.configure(fg_color=BG)

    # TOP NAVIGATION
    topbar = ctk.CTkFrame(
        header_frame,
        fg_color="transparent"
    )
    topbar.pack(fill="x", padx=45, pady=(22, 8))

    ctk.CTkButton(
        topbar,
        text="←  Dashboard",
        width=125,
        height=34,
        corner_radius=8,
        fg_color=WHITE,
        hover_color="#EDF0F6",
        text_color=NAVY,
        border_width=1,
        border_color=BORDER,
        font=("Arial", 12),
        command=show_dashboard
    ).pack(side="left")

    ctk.CTkLabel(
        topbar,
        text="LEARNING SPACE   /   FLASHCARDS",
        font=("Arial", 10, "bold"),
        text_color=MUTED
    ).pack(side="right")

    # PAGE INTRODUCTION
    intro = ctk.CTkFrame(
        header_frame,
        fg_color="transparent"
    )
    intro.pack(fill="x", padx=48, pady=(15, 20))

    ctk.CTkLabel(
        intro,
        text="Let's practice.",
        font=("Arial", 32, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        intro,
        text="A little progress every day. Build your vocabulary one card at a time.",
        font=("Arial", 13),
        text_color=MUTED
    ).pack(anchor="w", pady=(7, 0))

    # =====================================
    # MAIN CONTAINER - SCROLLABLE CONTENT
    # =====================================
    main = ctk.CTkFrame(
        content_frame,
        fg_color=BG,
        corner_radius=0
    )
    main.pack(fill="both", expand=True, padx=0, pady=0)

    # =====================================
    # LOAD TOPICS
    # =====================================
    try:
        topic_response = api_get(
            f"{BASE_URL}/topics/",
            headers=api_headers(),
            timeout=12
        )
        topic_response.raise_for_status()
        topics = topic_response.json() or []

        my_topic_response = api_get(
            f"{BASE_URL}/my-topics/",
            headers=api_headers(),
            timeout=12
        )
        my_topic_response.raise_for_status()
        my_topics = my_topic_response.json() or []

    except Exception as exc:
        messagebox.showerror(
            "Flashcards",
            f"Could not load topics: {exc}"
        )
        return

    options = ["All topics"] + [
        t.get("name", "Topic") for t in topics
    ]

    topic_map = {
        t.get("name", "Topic"): t.get("id")
        for t in topics
    }

    my_topic_map = {}

    for topic in my_topics:
        label = "My: " + topic.get("name", "My Topic")
        options.append(label)
        my_topic_map[label] = topic["id"]

    # =====================================
    # CENTER CONTENT
    # =====================================
    content_area = ctk.CTkFrame(
        main,
        fg_color="transparent"
    )
    content_area.pack(
        fill="both",
        expand=True,
        padx=48,
        pady=(0, 30)
    )

    # =====================================
    # STUDY CONFIGURATION CARD
    # =====================================
    panel = ctk.CTkFrame(
        content_area,
        fg_color=WHITE,
        corner_radius=20,
        border_width=1,
        border_color=BORDER
    )
    panel.pack(
        fill="x",
        padx=0,
        pady=5
    )

    # Panel heading
    panel_header = ctk.CTkFrame(
        panel,
        fg_color="transparent"
    )
    panel_header.pack(
        fill="x",
        padx=30,
        pady=(28, 22)
    )

    heading_left = ctk.CTkFrame(
        panel_header,
        fg_color="transparent"
    )
    heading_left.pack(side="left")

    ctk.CTkLabel(
        heading_left,
        text="Choose your learning path",
        font=("Arial", 19, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        heading_left,
        text="Personalize what you want to practice today.",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(anchor="w", pady=(5, 0))

    ctk.CTkLabel(
        panel_header,
        text="01 / 02",
        font=("Arial", 11, "bold"),
        text_color=PRIMARY,
        fg_color=LIGHT_BLUE,
        corner_radius=8,
        padx=12,
        pady=7
    ).pack(side="right")

    # Separator
    ctk.CTkFrame(
        panel,
        height=1,
        fg_color=BORDER
    ).pack(fill="x", padx=30)

    # =====================================
    # LEARNING PATH OPTIONS
    # =====================================
    path_section = ctk.CTkFrame(
        panel,
        fg_color="transparent"
    )
    path_section.pack(
        fill="x",
        padx=30,
        pady=(22, 15)
    )

    ctk.CTkLabel(
        path_section,
        text="LEARNING COLLECTION",
        font=("Arial", 11, "bold"),
        text_color=MUTED
    ).pack(anchor="w", pady=(0, 12))

    path_row = ctk.CTkFrame(
        path_section,
        fg_color="transparent"
    )
    path_row.pack(fill="x")

    path_row.grid_columnconfigure(0, weight=1)
    path_row.grid_columnconfigure(1, weight=1)

    # All vocabulary card
    all_card = ctk.CTkFrame(
        path_row,
        fg_color=LIGHT_BLUE,
        corner_radius=13,
        border_width=1,
        border_color="#DCE3FF"
    )
    all_card.grid(
        row=0,
        column=0,
        sticky="nsew",
        padx=(0, 7)
    )

    ctk.CTkLabel(
        all_card,
        text="▤",
        font=("Arial", 25),
        text_color=PRIMARY
    ).pack(anchor="w", padx=17, pady=(14, 4))

    ctk.CTkLabel(
        all_card,
        text="All vocabulary",
        font=("Arial", 14, "bold"),
        text_color=NAVY
    ).pack(anchor="w", padx=17)

    ctk.CTkLabel(
        all_card,
        text="Explore your entire collection",
        font=("Arial", 11),
        text_color=MUTED
    ).pack(anchor="w", padx=17, pady=(4, 15))


    ctk.CTkButton(
        all_card,
        text="View all words  →",
        height=34,
        fg_color=PRIMARY,
        hover_color=PRIMARY_HOVER,
        command=lambda: show_flashcard_library(False)
    ).pack(fill="x", padx=15, pady=(0, 14))


    # Favorites card
    favorite_card = ctk.CTkFrame(
        path_row,
        fg_color=SOFT_BG,
        corner_radius=13,
        border_width=1,
        border_color=BORDER
    )
    favorite_card.grid(
        row=0,
        column=1,
        sticky="nsew",
        padx=(7, 0)
    )

    ctk.CTkLabel(
        favorite_card,
        text="☆",
        font=("Arial", 25),
        text_color="#D69B45"
    ).pack(anchor="w", padx=17, pady=(14, 4))

    ctk.CTkLabel(
        favorite_card,
        text="My favorites",
        font=("Arial", 14, "bold"),
        text_color=NAVY
    ).pack(anchor="w", padx=17)

    ctk.CTkLabel(
        favorite_card,
        text="Review your saved vocabulary",
        font=("Arial", 11),
        text_color=MUTED
    ).pack(anchor="w", padx=17, pady=(4, 15))

    ctk.CTkButton(
        favorite_card,
        text="View favorites  →",
        height=34,
        fg_color="#FFF2CC",
        hover_color="#FFE5A3",
        text_color="#946200",
        command=lambda: show_flashcard_library(True)
    ).pack(fill="x", padx=15, pady=(0, 14))

    # =====================================
    # TOPIC SELECTOR
    # =====================================
    topic_section = ctk.CTkFrame(
        panel,
        fg_color="transparent"
    )
    topic_section.pack(
        fill="x",
        padx=30,
        pady=(15, 18)
    )

    ctk.CTkLabel(
        topic_section,
        text="SELECT A TOPIC",
        font=("Arial", 11, "bold"),
        text_color=MUTED
    ).pack(anchor="w", pady=(0, 9))

    topic_select = ctk.CTkOptionMenu(
        topic_section,
        values=options,
        height=43,
        corner_radius=9,
        fg_color=WHITE,
        button_color=LIGHT_BLUE,
        button_hover_color="#DCE3FF",
        dropdown_fg_color=WHITE,
        dropdown_text_color=NAVY,
        text_color=NAVY,
        font=("Arial", 13),
        dropdown_font=("Arial", 12),
        dynamic_resizing=False
    )
    topic_select.pack(fill="x")

    topic_select.set("All topics")

    # =====================================
    # FAVORITE FILTER
    # =====================================
    filter_card = ctk.CTkFrame(
        panel,
        fg_color=SOFT_BG,
        corner_radius=12,
        border_width=1,
        border_color=BORDER
    )
    filter_card.pack(
        fill="x",
        padx=30,
        pady=(0, 20)
    )

    favorite_row = ctk.CTkFrame(
        filter_card,
        fg_color="transparent"
    )
    favorite_row.pack(
        fill="x",
        padx=17,
        pady=14
    )

    favorites_only = ctk.CTkCheckBox(
        favorite_row,
        text="Study favorite words only",
        font=("Arial", 13, "bold"),
        text_color=NAVY,
        fg_color=PRIMARY,
        hover_color=PRIMARY_HOVER,
        border_color="#B8C2D8",
        corner_radius=5
    )
    favorites_only.pack(side="left")

    ctk.CTkLabel(
        favorite_row,
        text="Optional",
        font=("Arial", 10),
        text_color=MUTED
    ).pack(side="right")

    # =====================================
    # SESSION INFORMATION
    # =====================================
    info = ctk.CTkFrame(
        panel,
        fg_color="transparent"
    )
    info.pack(
        fill="x",
        padx=30,
        pady=(0, 18)
    )

    ctk.CTkLabel(
        info,
        text="✦",
        font=("Arial", 17),
        text_color=PRIMARY
    ).pack(side="left", padx=(0, 9))

    ctk.CTkLabel(
        info,
        text="Pronunciation, meanings and examples are available on your cards.",
        font=("Arial", 11),
        text_color=MUTED,
        wraplength=650,
        justify="left"
    ).pack(side="left")

    # =====================================
    # START BUTTON
    # =====================================

    def begin():
        global flashcard_words
        global flashcard_index, flashcard_flipped
        global flashcard_correct, flashcard_wrong
        global flashcard_answered
        global flashcard_started_ids

        selected = topic_select.get()

        try:
            if selected == "All topics":
                flashcard_words = load_all_vocabulary_records()

            elif selected in my_topic_map:
                response = api_get(
                    f"{BASE_URL}/my-topics/{my_topic_map[selected]}/vocabulary",
                    headers=api_headers(),
                    timeout=15
                )
                response.raise_for_status()
                flashcard_words = extract_list(response.json())

            else:
                params = {
                    "skip": 0,
                    "limit": 1000
                }

                if selected in topic_map:
                    params["topic_id"] = topic_map[selected]

                response = api_get(
                    f"{BASE_URL}/vocabulary/",
                    params=params,
                    headers=api_headers(),
                    timeout=20
                )
                response.raise_for_status()
                flashcard_words = extract_list(response.json())

            if favorites_only.get():
                flashcard_words = [
                    word for word in flashcard_words
                    if is_favorite_word(word)
                ]

            if not flashcard_words:
                messagebox.showinfo(
                    "Flashcards",
                    "No words found for this selection."
                )
                return

            flashcard_index = 0
            flashcard_flipped = False
            flashcard_correct = 0
            flashcard_wrong = 0
            flashcard_answered = set()
            flashcard_started_ids = set()

            show_flashcard()

        except Exception as exc:
            messagebox.showerror(
                "Flashcards Error",
                str(exc)
            )


    start_area = ctk.CTkFrame(
        panel,
        fg_color="transparent"
    )
    start_area.pack(
        fill="x",
        padx=30,
        pady=(0, 28)
    )

    ctk.CTkButton(
        start_area,
        text="Begin learning   →",
        height=48,
        corner_radius=11,
        fg_color=PRIMARY,
        hover_color=PRIMARY_HOVER,
        text_color=WHITE,
        font=("Arial", 14, "bold"),
        command=begin
    ).pack(fill="x")


def start_topic_flashcards(topic, words):
    global flashcard_words
    global flashcard_index, flashcard_flipped
    global flashcard_correct, flashcard_wrong
    global flashcard_answered, flashcard_started_ids

    if not words:
        messagebox.showinfo(
            "Flashcards",
            "This topic has no vocabulary to study."
        )
        return

    # Khởi tạo bộ từ vựng của Topic được chọn
    flashcard_words = list(words)

    # Đặt lại trạng thái học
    flashcard_index = 0
    flashcard_flipped = False
    flashcard_correct = 0
    flashcard_wrong = 0
    flashcard_answered = set()
    flashcard_started_ids = set()

    # Mở màn hình học Flashcards
    show_flashcard()


def show_flashcard():
    global flashcard_flipped
    global flashcard_started_ids

    clear_content()

    # =====================================
    # DESIGN COLORS
    # =====================================
    BG = "#F7F8FC"
    WHITE = "#FFFFFF"
    NAVY = "#202B45"
    MUTED = "#8992A5"
    PRIMARY = "#536FE8"
    PRIMARY_HOVER = "#405BD0"
    LIGHT_BLUE = "#EEF1FF"
    BORDER = "#E7EAF0"
    GREEN = "#15966A"
    LIGHT_GREEN = "#E8F7F0"
    RED = "#D95757"
    LIGHT_RED = "#FFF0F0"

    # =====================================
    # CHECK VOCABULARY
    # =====================================
    if not flashcard_words:
        ctk.CTkLabel(
            content_frame,
            text="No vocabulary available.",
            font=("Arial", 17),
            text_color=MUTED
        ).pack(pady=60)
        return

    item = flashcard_words[flashcard_index]

    total = len(flashcard_words)
    current = flashcard_index + 1
    progress_value = current / total

    # =====================================
    # MAIN CCONTAINER*****
    # =====================================
    main = ctk.CTkFrame(
        content_frame,
        fg_color=BG,
        corner_radius=0
    )
    main.pack(fill="both", expand=True)

    # =====================================
    # TOP NAVIGATION
    # =====================================
    topbar = ctk.CTkFrame(
        main,
        fg_color="transparent"
    )
    topbar.pack(
        fill="x",
        padx=42,
        pady=(22, 8)
    )

    ctk.CTkButton(
        topbar,
        text="←  Back to setup",
        width=145,
        height=36,
        corner_radius=9,
        fg_color=WHITE,
        hover_color="#EDF0F6",
        text_color=NAVY,
        border_width=1,
        border_color=BORDER,
        font=("Arial", 12),
        command=show_flashcards
    ).pack(side="left")

    ctk.CTkLabel(
        topbar,
        text="FLASHCARDS  /  STUDY SESSION",
        font=("Arial", 10, "bold"),
        text_color=MUTED
    ).pack(side="right")

    # =====================================
    # PAGE TITLE
    # =====================================
    heading = ctk.CTkFrame(
        main,
        fg_color="transparent"
    )
    heading.pack(
        fill="x",
        padx=45,
        pady=(17, 10)
    )

    ctk.CTkLabel(
        heading,
        text="Focus on your words.",
        font=("Arial", 27, "bold"),
        text_color=NAVY
    ).pack(anchor="w")

    ctk.CTkLabel(
        heading,
        text="Take your time. Recall the meaning before flipping the card.",
        font=("Arial", 12),
        text_color=MUTED
    ).pack(anchor="w", pady=(5, 0))

    # =====================================
    # PROGRESS SECTION
    # =====================================
    progress_area = ctk.CTkFrame(
        main,
        fg_color=WHITE,
        corner_radius=13,
        border_width=1,
        border_color=BORDER
    )
    progress_area.pack(
        fill="x",
        padx=45,
        pady=(12, 12)
    )

    progress_header = ctk.CTkFrame(
        progress_area,
        fg_color="transparent"
    )
    progress_header.pack(
        fill="x",
        padx=18,
        pady=(13, 7)
    )

    ctk.CTkLabel(
        progress_header,
        text=f"CARD {current:02d} OF {total:02d}",
        font=("Arial", 11, "bold"),
        text_color=NAVY
    ).pack(side="left")

    ctk.CTkLabel(
        progress_header,
        text=f"{int(progress_value * 100)}% completed",
        font=("Arial", 11),
        text_color=PRIMARY
    ).pack(side="right")

    progress_bar = ctk.CTkProgressBar(
        progress_area,
        height=7,
        corner_radius=5,
        fg_color="#E9ECF4",
        progress_color=PRIMARY
    )
    progress_bar.pack(
        fill="x",
        padx=18,
        pady=(0, 14)
    )
    progress_bar.set(progress_value)

    # =====================================
    # LEARNING CARD
    # =====================================
    card_area = ctk.CTkFrame(
        main,
        fg_color="transparent"
    )
    card_area.pack(
        fill="both",
        expand=True,
        padx=45,
        pady=(5, 5)
    )

    card = ctk.CTkFrame(
        card_area,
        fg_color=WHITE,
        corner_radius=22,
        border_width=1,
        border_color=BORDER
    )
    card.pack(
        fill="both",
        expand=True
    )

    # Small card label
    card_top = ctk.CTkFrame(
        card,
        fg_color="transparent"
    )
    card_top.pack(
        fill="x",
        padx=30,
        pady=(23, 5)
    )

    ctk.CTkLabel(
        card_top,
        text="VOCABULARY CARD",
        font=("Arial", 10, "bold"),
        text_color=MUTED
    ).pack(side="left")

    ctk.CTkLabel(
        card_top,
        text="✦",
        font=("Arial", 18),
        text_color="#D6A64D"
    ).pack(side="right")

    # Word / meaning
    word_area = ctk.CTkFrame(
        card,
        fg_color="transparent"
    )
    word_area.pack(
        fill="both",
        expand=True,
        padx=35,
        pady=10
    )

    if flashcard_flipped:
        label_text = "MEANING"
        display_text = item.get("meaning") or "No meaning available"
        display_color = NAVY
    else:
        label_text = "ENGLISH WORD"
        display_text = item.get("word") or "Unknown"
        display_color = PRIMARY

    ctk.CTkLabel(
        word_area,
        text=label_text,
        font=("Arial", 11, "bold"),
        text_color=MUTED
    ).pack(pady=(15, 12))

    ctk.CTkLabel(
        word_area,
        text=display_text,
        font=("Arial", 29, "bold"),
        text_color=display_color,
        wraplength=650,
        justify="center"
    ).pack(pady=(5, 10))

    # Additional information on the front/back
    if not flashcard_flipped:
        phonetic = item.get("phonetic") or ""
        part_of_speech = item.get("part_of_speech") or ""

        if phonetic:
            ctk.CTkLabel(
                word_area,
                text=phonetic,
                font=("Arial", 14),
                text_color=MUTED
            ).pack(pady=(0, 6))

        if part_of_speech:
            ctk.CTkLabel(
                word_area,
                text=part_of_speech.upper(),
                font=("Arial", 10, "bold"),
                text_color=PRIMARY,
                fg_color=LIGHT_BLUE,
                corner_radius=7,
                padx=12,
                pady=5
            ).pack(pady=5)

    else:
        example = item.get("example") or ""

        if example:
            ctk.CTkFrame(
                word_area,
                height=1,
                fg_color=BORDER
            ).pack(fill="x", pady=(12, 12))

            ctk.CTkLabel(
                word_area,
                text="EXAMPLE",
                font=("Arial", 10, "bold"),
                text_color=MUTED
            ).pack(pady=(0, 6))

            ctk.CTkLabel(
                word_area,
                text=example,
                font=("Arial", 13),
                text_color=NAVY,
                wraplength=650,
                justify="center"
            ).pack(pady=(0, 5))

            example_meaning = item.get("example_meaning") or ""

            if example_meaning:
                ctk.CTkLabel(
                    word_area,
                    text=example_meaning,
                    font=("Arial", 11),
                    text_color=MUTED,
                    wraplength=650,
                    justify="center"
                ).pack()

    # =====================================
    # FLIP BUTTON
    # =====================================
    flip_area = ctk.CTkFrame(
        card,
        fg_color="transparent"
    )
    flip_area.pack(
        fill="x",
        padx=30,
        pady=(0, 20)
    )

    ctk.CTkButton(
        flip_area,
        text="↻   Flip card" if not flashcard_flipped else "↻   Show English word",
        height=43,
        corner_radius=10,
        fg_color=PRIMARY,
        hover_color=PRIMARY_HOVER,
        text_color=WHITE,
        font=("Arial", 13, "bold"),
        command=flip_flashcard
    ).pack(fill="x")

    # =====================================
    # RATING BUTTONS
    # =====================================
    if flashcard_flipped:

        rating_area = ctk.CTkFrame(
            main,
            fg_color="transparent"
        )
        rating_area.pack(
            fill="x",
            padx=45,
            pady=(12, 5)
        )

        ctk.CTkLabel(
            rating_area,
            text="How well did you remember?",
            font=("Arial", 12, "bold"),
            text_color=NAVY
        ).pack(pady=(0, 10))

        rating_buttons = ctk.CTkFrame(
            rating_area,
            fg_color="transparent"
        )
        rating_buttons.pack()

        ctk.CTkButton(
            rating_buttons,
            text="✕  Needs review",
            width=175,
            height=42,
            corner_radius=10,
            fg_color=LIGHT_RED,
            hover_color="#FFE0E0",
            text_color=RED,
            font=("Arial", 12, "bold"),
            command=lambda: rate_flashcard(False)
        ).pack(side="left", padx=7)

        ctk.CTkButton(
            rating_buttons,
            text="✓  Remembered",
            width=175,
            height=42,
            corner_radius=10,
            fg_color=LIGHT_GREEN,
            hover_color="#D5F0E2",
            text_color=GREEN,
            font=("Arial", 12, "bold"),
            command=lambda: rate_flashcard(True)
        ).pack(side="left", padx=7)

    else:
        ctk.CTkLabel(
            main,
            text="Try to recall the meaning before revealing the answer.",
            font=("Arial", 11),
            text_color=MUTED
        ).pack(pady=(8, 5))

    # =====================================
    # NAVIGATION
    # =====================================
    navigation = ctk.CTkFrame(
        main,
        fg_color="transparent"
    )
    navigation.pack(
        fill="x",
        padx=45,
        pady=(10, 8)
    )

    ctk.CTkButton(
        navigation,
        text="←  Previous",
        width=125,
        height=37,
        corner_radius=9,
        fg_color=WHITE,
        hover_color="#EDF0F6",
        text_color=NAVY,
        border_width=1,
        border_color=BORDER,
        font=("Arial", 12),
        command=previous_flashcard
    ).pack(side="left")

    ctk.CTkLabel(
        navigation,
        text=f"{flashcard_correct} remembered     ·     {flashcard_wrong} need review",
        font=("Arial", 11),
        text_color=MUTED
    ).pack(side="left", expand=True)

    ctk.CTkButton(
        navigation,
        text="Next  →",
        width=125,
        height=37,
        corner_radius=9,
        fg_color=WHITE,
        hover_color="#EDF0F6",
        text_color=NAVY,
        border_width=1,
        border_color=BORDER,
        font=("Arial", 12),
        command=next_flashcard
    ).pack(side="right")

    # =====================================
    # EXTRA PRACTICE TOOLS
    # =====================================
    tools_area = ctk.CTkFrame(
        main,
        fg_color="transparent"
    )
    tools_area.pack(
        fill="x",
        padx=45,
        pady=(5, 22)
    )

    ctk.CTkLabel(
        tools_area,
        text="MORE WAYS TO PRACTICE",
        font=("Arial", 10, "bold"),
        text_color=MUTED
    ).pack(pady=(0, 8))

    tools_row = ctk.CTkFrame(
        tools_area,
        fg_color="transparent"
    )
    tools_row.pack()

    ctk.CTkButton(
        tools_row,
        text="✓  Take a quiz",
        width=175,
        height=38,
        corner_radius=9,
        fg_color="#E8F7F0",
        hover_color="#D5F0E2",
        text_color=GREEN,
        font=("Arial", 12, "bold"),
        command=start_quiz
    ).pack(side="left", padx=6)

    ctk.CTkButton(
        tools_row,
        text="⌨  Practice typing",
        width=195,
        height=38,
        corner_radius=9,
        fg_color=LIGHT_BLUE,
        hover_color="#DCE3FF",
        text_color=PRIMARY,
        font=("Arial", 12, "bold"),
        command=start_learn_mode
    ).pack(side="left", padx=6)

def rate_flashcard(remembered):
    global flashcard_correct, flashcard_wrong, flashcard_answered, flashcard_index, flashcard_flipped
    current_id = flashcard_words[flashcard_index].get("id", flashcard_index)
    if current_id not in flashcard_answered:
        flashcard_answered.add(current_id)
        if remembered:
            flashcard_correct += 1
        else:
            flashcard_wrong += 1
    flashcard_index += 1
    flashcard_flipped = False
    if flashcard_index >= len(flashcard_words):
        show_flashcard_result()
    else:
        show_flashcard()


def show_flashcard_result():
    clear_content()
    total = flashcard_correct + flashcard_wrong
    percent = round(flashcard_correct * 100 / total) if total else 0
    page_header("Flashcard Results", "Your learning session summary.", show_flashcards)
    panel = ctk.CTkFrame(content_frame, fg_color=WHITE, corner_radius=18)
    panel.pack(fill="x", padx=40, pady=25)
    ctk.CTkLabel(panel, text=f"{percent}%", font=("Arial", 42, "bold"), text_color=BLUE).pack(pady=(24, 6))
    ctk.CTkLabel(panel, text=f"Remembered {flashcard_correct} / {total} rated words", font=("Arial", 18, "bold"), text_color=NAVY).pack(pady=6)
    ctk.CTkLabel(panel, text=f"Needs review: {flashcard_wrong}").pack(pady=6)
    ctk.CTkButton(panel, text="STUDY AGAIN", height=42, command=show_flashcards).pack(fill="x", padx=24, pady=(18, 8))
    ctk.CTkButton(panel, text="BACK TO DASHBOARD", fg_color=NAVY_LIGHT, height=42, command=show_dashboard).pack(fill="x", padx=24, pady=(0, 24))


def flip_flashcard():
    global flashcard_flipped
    flashcard_flipped = not flashcard_flipped
    show_flashcard()


def next_flashcard():
    global flashcard_index, flashcard_flipped

    if not flashcard_words:
        return

    flashcard_index = (flashcard_index + 1) % len(flashcard_words)
    flashcard_flipped = False
    show_flashcard()


def previous_flashcard():
    global flashcard_index, flashcard_flipped

    if not flashcard_words:
        return

    flashcard_index = (flashcard_index - 1) % len(flashcard_words)
    flashcard_flipped = False
    show_flashcard()


# ==================================================
# 9.1 QUIZ MODE (LOCAL PRACTICE USING LOADED VOCABULARY)
# ==================================================


def show_system_quiz_topics():
    """Hiển thị danh sách Topic có sẵn trong hệ thống."""
    clear_content()
    page_header(
        "System Topics",
        "Choose a topic to practice shared vocabulary."
    )

    try:
        response = api_get(
            f"{BASE_URL}/topics/",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        topics = extract_list(response.json())

    except Exception as e:
        messagebox.showerror("Quiz Error", f"Cannot load system topics:\n{e}")
        show_quiz_menu()
        return

    if not topics:
        ctk.CTkLabel(
            content_frame,
            text="No system topics available.",
            text_color=MUTED,
            font=("Arial", 15)
        ).pack(pady=30)
        return

    # Sử dụng thanh cuộn chính của ứng dụng
    scroll = content_frame

    for topic in topics:
        topic_id = topic.get("id")
        topic_name = topic.get("name", "Unnamed Topic")

        card = ctk.CTkFrame(
            scroll,
            fg_color=CARD,
            corner_radius=12
        )
        card.pack(fill="x", pady=7)

        ctk.CTkLabel(
            card,
            text=topic_name,
            font=("Arial", 17, "bold"),
            text_color=TEXT
        ).pack(side="left", padx=20, pady=18)

        ctk.CTkButton(
            card,
            text="SELECT",
            width=110,
            height=36,
            command=lambda tid=topic_id, name=topic_name:
                configure_quiz("system", tid, name)
        ).pack(side="right", padx=18, pady=12)

    back_bar = ctk.CTkFrame(
    content_frame,
    fg_color="transparent"
    )
    back_bar.pack(fill="x", padx=25, pady=12)

    ctk.CTkButton(
        back_bar,
        text="BACK",
        width=110,
        command=show_quiz_menu
    ).pack(anchor="w")

def show_my_learning_quiz():
    """Cho phép chọn Project hoặc My Topic cá nhân."""
    clear_content()
    page_header(
        "My Learning",
        "Choose your own Projects or personal Topics."
    )

    # Sử dụng vùng cuộn chính của ứng dụng.
    # Không tạo thêm CTkScrollableFrame bên trong.
    scroll = content_frame
    # -------------------------
    # MY PROJECTS
    # -------------------------
    ctk.CTkLabel(
        scroll,
        text="MY PROJECTS",
        font=("Arial", 19, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(5, 12))

    try:
        response = api_get(
            f"{BASE_URL}/projects/",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        projects = extract_list(response.json())

    except Exception as e:
        messagebox.showerror("Quiz Error", f"Cannot load Projects:\n{e}")
        return

    if projects:
        for project in projects:
            project_id = project.get("id")
            project_name = (
                project.get("name")
                or project.get("project_name")
                or "Unnamed Project"
            )

            card = ctk.CTkFrame(
                scroll,
                fg_color=CARD,
                corner_radius=12
            )
            card.pack(fill="x", pady=6)

            ctk.CTkLabel(
                card,
                text=project_name,
                font=("Arial", 16, "bold"),
                text_color=TEXT
            ).pack(side="left", padx=18, pady=16)

            ctk.CTkButton(
                card,
                text="OPEN",
                width=100,
                command=lambda p=project:
                    show_project_quiz_topics(p)
            ).pack(side="right", padx=15, pady=10)
    else:
        ctk.CTkLabel(
            scroll,
            text="You haven't created any Projects yet.",
            text_color=MUTED
        ).pack(anchor="w", pady=8)

    # -------------------------
    # MY PERSONAL TOPICS
    # -------------------------
    ctk.CTkLabel(
        scroll,
        text="MY TOPICS",
        font=("Arial", 19, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(28, 12))

    try:
        response = api_get(
            f"{BASE_URL}/my-topics/",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        my_topics = extract_list(response.json())

    except Exception as e:
        messagebox.showerror("Quiz Error", f"Cannot load My Topics:\n{e}")
        return

    if my_topics:
        for topic in my_topics:
            topic_id = topic.get("id")
            topic_name = topic.get("name", "Unnamed Topic")

            card = ctk.CTkFrame(
                scroll,
                fg_color=CARD,
                corner_radius=12
            )
            card.pack(fill="x", pady=6)

            ctk.CTkLabel(
                card,
                text=topic_name,
                font=("Arial", 16, "bold"),
                text_color=TEXT
            ).pack(side="left", padx=18, pady=16)

            ctk.CTkButton(
                card,
                text="SELECT",
                width=100,
                command=lambda tid=topic_id, name=topic_name:
                    configure_quiz("my_topic", tid, name)
            ).pack(side="right", padx=15, pady=10)
    else:
        ctk.CTkLabel(
            scroll,
            text="You haven't created any personal Topics yet.",
            text_color=MUTED
        ).pack(anchor="w", pady=8)

    back_bar = ctk.CTkFrame(
    content_frame,
    fg_color="transparent"
    )
    back_bar.pack(fill="x", padx=25, pady=(5, 12))

    ctk.CTkButton(
        back_bar,
        text="BACK",
        width=110,
        command=show_quiz_menu
    ).pack(anchor="w")

def show_project_quiz_topics(project):
    """Chọn toàn bộ từ vựng Project hoặc một Topic trong Project."""
    project_id = project.get("id")
    project_name = (
        project.get("name")
        or project.get("project_name")
        or "My Project"
    )

    clear_content()
    page_header(
        project_name,
        "Choose all project vocabulary or a specific topic."
    )

    # Lựa chọn toàn bộ từ vựng trong Project.
    all_card = ctk.CTkFrame(
        content_frame,
        fg_color=CARD,
        corner_radius=12
    )
    all_card.pack(fill="x", padx=25, pady=(15, 8))

    ctk.CTkLabel(
        all_card,
        text="ALL PROJECT VOCABULARY",
        font=("Arial", 16, "bold"),
        text_color=TEXT
    ).pack(side="left", padx=18, pady=18)

    ctk.CTkButton(
        all_card,
        text="SELECT",
        width=100,
        command=lambda: configure_quiz(
            "project", project_id, project_name
        )
    ).pack(side="right", padx=15, pady=10)

    ctk.CTkLabel(
        content_frame,
        text="OR CHOOSE A PROJECT TOPIC",
        font=("Arial", 16, "bold"),
        text_color=TEXT
    ).pack(anchor="w", padx=25, pady=(22, 10))

    try:
        response = api_get(
            f"{BASE_URL}/projects/{project_id}/topics",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        topics = extract_list(response.json())

    except Exception as e:
        messagebox.showerror("Quiz Error", f"Cannot load Project Topics:\n{e}")
        return

    # Sử dụng vùng cuộn chính của ứng dụng.
    scroll = content_frame

    if not topics:
        ctk.CTkLabel(
            scroll,
            text="This Project doesn't have any Topics yet.",
            text_color=MUTED
        ).pack(pady=15)
    else:
        for topic in topics:
            topic_id = topic.get("id")
            topic_name = (
                topic.get("name")
                or topic.get("topic_name")
                or "Unnamed Topic"
            )

            card = ctk.CTkFrame(
                scroll,
                fg_color=CARD,
                corner_radius=12
            )
            card.pack(fill="x", pady=6)

            ctk.CTkLabel(
                card,
                text=topic_name,
                font=("Arial", 16, "bold"),
                text_color=TEXT
            ).pack(side="left", padx=18, pady=16)

            ctk.CTkButton(
                card,
                text="SELECT",
                width=100,
                command=lambda tid=topic_id, name=topic_name:
                    configure_quiz(
                        "project_topic",
                        project_id,
                        name,
                        tid
                    )
            ).pack(side="right", padx=15, pady=10)

    back_bar = ctk.CTkFrame(
    content_frame,
    fg_color="transparent"
    )
    back_bar.pack(fill="x", padx=25, pady=(5, 12))

    ctk.CTkButton(
        back_bar,
        text="BACK",
        width=110,
        command=show_my_learning_quiz
    ).pack(anchor="w")


def configure_quiz(mode, source_id, source_name, topic_id=None):
    global quiz_mode, quiz_source_id, quiz_source_name
    global quiz_topic_id, quiz_question_limit

    quiz_mode = mode
    quiz_source_id = source_id
    quiz_source_name = source_name
    quiz_topic_id = topic_id

    clear_content()

    page_header(
        "Quiz Settings",
        f"Source: {source_name}"
    )

    card = ctk.CTkFrame(
        content_frame,
        fg_color=CARD,
        corner_radius=16
    )
    card.pack(fill="x", padx=40, pady=30)

    ctk.CTkLabel(
        card,
        text="HOW MANY QUESTIONS?",
        font=("Arial", 20, "bold"),
        text_color=TEXT
    ).pack(pady=(25, 15))

    selected_count = ctk.StringVar(value="1")

    count_menu = ctk.CTkOptionMenu(
        card,
        values=["1", "5", "10", "20", "All"],
        variable=selected_count,
        width=200,
        height=42
    )
    count_menu.pack(pady=10)

    ctk.CTkLabel(
        card,
        text="Each question has four answer choices.",
        font=("Arial", 13),
        text_color=MUTED
    ).pack(pady=10)

    def begin():
        global quiz_question_limit

        value = selected_count.get()
        quiz_question_limit = None if value == "All" else int(value)

        load_quiz_words(
            quiz_mode,
            quiz_source_id,
            quiz_topic_id,
            quiz_question_limit
        )

    ctk.CTkButton(
        card,
        text="START QUIZ",
        height=45,
        width=200,
        command=begin
    ).pack(pady=(15, 25))

    ctk.CTkButton(
        content_frame,
        text="BACK",
        command=(
            show_system_quiz_topics
            if mode == "system"
            else show_my_learning_quiz
        )
    ).pack(anchor="w", padx=25, pady=10)


def load_quiz_words(mode, source_id, topic_id=None, question_limit=None):
    global quiz_all_words, quiz_words
    global quiz_index, quiz_score, quiz_started_ids
    global quiz_answered, quiz_wrong_words

    try:
        if mode == "system":
            # Tải tất cả từ thuộc Topic hệ thống, có phân trang.
            all_items = []
            skip = 0

            while True:
                response = api_get(
                    f"{BASE_URL}/vocabulary/",
                    params={
                        "skip": skip,
                        "limit": 100,
                        "topic_id": source_id
                    },
                    headers=api_headers(),
                    timeout=20
                )
                response.raise_for_status()

                batch = extract_list(response.json())
                all_items.extend(batch)

                if len(batch) < 100:
                    break

                skip += 100

            quiz_all_words = all_items

        elif mode == "project":
            response = api_get(
                f"{BASE_URL}/projects/{source_id}/vocabulary",
                headers=api_headers(),
                timeout=20
            )
            response.raise_for_status()
            quiz_all_words = extract_list(response.json())

        elif mode == "project_topic":
            response = api_get(
                f"{BASE_URL}/projects/{source_id}/vocabulary",
                params={"topic_id": topic_id},
                headers=api_headers(),
                timeout=20
            )
            response.raise_for_status()
            quiz_all_words = extract_list(response.json())

        elif mode == "my_topic":
            response = api_get(
                f"{BASE_URL}/my-topics/{source_id}/vocabulary",
                headers=api_headers(),
                timeout=20
            )
            response.raise_for_status()
            quiz_all_words = extract_list(response.json())

        else:
            messagebox.showerror("Quiz Error", "Unknown Quiz source.")
            return

        # Chỉ lấy từ có đầy đủ từ vựng và nghĩa.
        valid_words = []

        for item in quiz_all_words:
            word = str(item.get("word") or "").strip()
            meaning = str(item.get("meaning") or "").strip()

            if not word or not meaning:
                continue

            item = dict(item)

            # Đánh dấu nguồn để không đăng ký nhầm từ vào Review.
            if mode == "system":
                item["_quiz_source"] = "library"

            elif mode == "my_topic":
                item["_quiz_source"] = item.get("source", "custom")

            else:
                item["_quiz_source"] = "project"

            valid_words.append(item)

        # Kiểm tra cần ít nhất 4 nghĩa khác nhau để tạo 4 đáp án.
        unique_meanings = {
            str(item.get("meaning", "")).strip()
            for item in valid_words
        }

        if len(unique_meanings) < 4:
            messagebox.showinfo(
                "Quiz",
                "This source needs at least 4 different meanings "
                "to create a quiz with 4 answer choices."
            )
            return

        random.shuffle(valid_words)

        if question_limit is not None:
            quiz_words = valid_words[:question_limit]
        else:
            quiz_words = valid_words

        if not quiz_words:
            messagebox.showinfo(
                "Quiz",
                "No vocabulary found in this source."
            )
            return

        quiz_all_words = valid_words

        quiz_index = 0
        quiz_score = 0
        quiz_started_ids = set()
        quiz_start_pending_ids = set()
        quiz_answered = False
        quiz_wrong_words = []
        show_quiz_question()

    except Exception as e:
        messagebox.showerror(
            "Quiz Error",
            f"Cannot load vocabulary:\n{e}"
        )

def show_quiz_menu():
    clear_content()

    page_header(
        "Quiz Practice",
        "Choose your learning mode and test your vocabulary."
    )

    container = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    container.pack(fill="both", expand=True, padx=30, pady=20)

    # System Topics
    system_card = ctk.CTkFrame(
        container,
        corner_radius=16,
        fg_color=CARD
    )
    system_card.pack(fill="x", pady=12)

    ctk.CTkLabel(
        system_card,
        text="SYSTEM TOPICS",
        font=("Arial", 21, "bold"),
        text_color=TEXT
    ).pack(anchor="w", padx=25, pady=(22, 8))

    ctk.CTkLabel(
        system_card,
        text="Practice vocabulary from the topics available to every user.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(anchor="w", padx=25, pady=(0, 15))

    ctk.CTkButton(
        system_card,
        text="CHOOSE SYSTEM TOPIC",
        height=44,
        corner_radius=10,
        command=show_system_quiz_topics
    ).pack(anchor="w", padx=25, pady=(0, 22))

    # My Learning
    personal_card = ctk.CTkFrame(
        container,
        corner_radius=16,
        fg_color=CARD
    )
    personal_card.pack(fill="x", pady=12)

    ctk.CTkLabel(
        personal_card,
        text="MY LEARNING",
        font=("Arial", 21, "bold"),
        text_color=TEXT
    ).pack(anchor="w", padx=25, pady=(22, 8))

    ctk.CTkLabel(
        personal_card,
        text="Practice vocabulary from your own Projects and My Topics.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(anchor="w", padx=25, pady=(0, 15))

    ctk.CTkButton(
        personal_card,
        text="OPEN MY LEARNING",
        height=44,
        corner_radius=10,
        fg_color=BLUE,
        command=show_my_learning_quiz
    ).pack(anchor="w", padx=25, pady=(0, 22))


def start_quiz(topic=None, topic_words=None):
    global quiz_words, quiz_all_words
    global quiz_index, quiz_score, quiz_started_ids
    global active_study_topic

    # Nếu mở Quiz từ Topic, giữ Vocabulary được chọn trên menu.
    if topic_words is not None:
        set_active_nav("Vocabulary")
        active_study_topic = topic
    else:
        set_active_nav("Quiz")
        show_quiz_menu()
        set_active_nav("Quiz")

    try:
        # =========================================
        # 1. LẤY TỪ VỰNG
        # =========================================
        if topic_words is not None:
            # Topic hệ thống sử dụng từ trong thư viện chung.
            quiz_all_words = []

            for item in topic_words:
                word_item = dict(item)
                word_item["_quiz_source"] = "library"
                quiz_all_words.append(word_item)
        else:
            # Chế độ Quiz thông thường: lấy toàn bộ từ.
            response = api_get(
                f"{BASE_URL}/vocabulary/",
                params={"skip": 0, "limit": 500},
                headers=api_headers(),
                timeout=15
            )
            response.raise_for_status()

            quiz_all_words = extract_list(response.json())

        # Chỉ giữ những từ có đủ từ tiếng Anh và nghĩa.
        quiz_all_words = [
            item for item in quiz_all_words
            if item.get("word") and item.get("meaning")
        ]

        # =========================================
        # 2. KIỂM TRA SỐ LƯỢNG TỪ
        # =========================================
        if len(quiz_all_words) < 4:
            messagebox.showinfo(
                "Quiz",
                "You need at least 4 vocabulary words "
                "in this selection to start a quiz."
            )
            return

        # =========================================
        # 3. KHỞI TẠO QUIZ
        # =========================================
        quiz_words = [
            random.choice(quiz_all_words)
        ]

        quiz_index = 0
        quiz_score = 0
        quiz_started_ids = set()
        quiz_start_pending_ids = set()
        quiz_answered = False
        quiz_wrong_words = []

# =========================================
# 4. HIỂN THỊ CÂU HỎI

        # =========================================
        # 4. HIỂN THỊ CÂU HỎI
        # =========================================
        show_quiz_question()

    except Exception as e:
        messagebox.showerror(
            "Quiz Error",
            str(e)
        )

def show_quiz_question():

    global quiz_options, quiz_started_ids, quiz_answered
    global answer_buttons, feedback_label

    clear_content()

    # KIỂM TRA: Hàm show_quiz_question() được gọi bao nhiêu lần?
    print(
        "QUIZ DEBUG:",
        "index =", quiz_index,
        "total =", len(quiz_words),
        "word_id =", (
            quiz_words[quiz_index].get("id")
            if quiz_index < len(quiz_words)
            else None
        )
    )

    if quiz_index >= len(quiz_words):
        show_quiz_result()
        return
    
    quiz_answered = False

    question = quiz_words[quiz_index]
    correct_meaning = str(question.get("meaning", "")).strip()

    # Tạo 3 đáp án nhiễu có nghĩa khác nhau.
    distractors = list({
        str(item.get("meaning", "")).strip()
        for item in quiz_all_words
        if str(item.get("meaning", "")).strip()
        and str(item.get("meaning", "")).strip() != correct_meaning
    })

    random.shuffle(distractors)

    quiz_options = [correct_meaning] + distractors[:3]
    random.shuffle(quiz_options)

    # Header
    page_header(
        "QUIZ PRACTICE",
        f"Source: {quiz_source_name}"
    )

    progress_frame = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    progress_frame.pack(fill="x", padx=30, pady=(10, 15))

    ctk.CTkLabel(
        progress_frame,
        text=f"Question {quiz_index + 1} of {len(quiz_words)}",
        font=("Arial", 15, "bold"),
        text_color=TEXT
    ).pack(side="left")

    ctk.CTkLabel(
        progress_frame,
        text=f"Score: {quiz_score}",
        font=("Arial", 15, "bold"),
        text_color=GREEN
    ).pack(side="right")

    # Question card
    question_card = ctk.CTkFrame(
        content_frame,
        fg_color=CARD,
        corner_radius=18
    )
    question_card.pack(
        fill="x",
        padx=40,
        pady=15
    )

    ctk.CTkLabel(
        question_card,
        text="CHOOSE THE CORRECT MEANING",
        font=("Arial", 14, "bold"),
        text_color=MUTED
    ).pack(pady=(30, 12))

    ctk.CTkLabel(
        question_card,
        text=str(question.get("word", "")),
        font=("Arial", 30, "bold"),
        text_color=TEXT,
        wraplength=600
    ).pack(padx=20, pady=(5, 25))

    phonetic = question.get("phonetic")

    if phonetic:
        ctk.CTkLabel(
            question_card,
            text=str(phonetic),
            font=("Arial", 15),
            text_color=MUTED
        ).pack(pady=(0, 20))

    
    # Answer buttons
    options_frame = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    options_frame.pack(fill="x", padx=40, pady=10)

    # Lưu các nút để đổi màu khi người học chọn đáp án.
    answer_buttons = {}

    for index, option in enumerate(quiz_options):
        answer_button = ctk.CTkButton(
            options_frame,
            text=f"{chr(65 + index)}.  {option}",
            height=52,
            corner_radius=10,
            fg_color="#FFFFFF",
            hover_color="#EFF6FF",
            text_color="#172B4D ",
            border_width=1,
            border_color=BLUE,
            anchor="w",
            command=lambda selected=option: answer_quiz(selected)
        )

        answer_button.pack(fill="x", pady=6)
        answer_buttons[option] = answer_button

    # Khu vực thông báo đúng / sai.
    feedback_label = ctk.CTkLabel(
        content_frame,
        text="",
        font=("Arial", 16, "bold"),
        text_color=TEXT,
        wraplength=650
    )
    feedback_label.pack(pady=(12, 5))


def answer_quiz(selected):
    global quiz_index, quiz_score, quiz_answered

    # Chặn nhấn nhiều lần.
    if quiz_answered:
        return

    quiz_answered = True

    if quiz_index >= len(quiz_words):
        return

    question = quiz_words[quiz_index]

    correct = str(question.get("meaning", "")).strip()
    is_correct = str(selected).strip() == correct

    # ==========================================
    # ĐĂNG KÝ TỪ VÀO REVIEW - CHẠY NỀN
    # ==========================================
    word_id = question.get("id")

    if (
        question.get("_quiz_source") == "library"
        and type(word_id) is int
        and word_id not in quiz_started_ids
        and word_id not in quiz_start_pending_ids
    ):
        quiz_start_pending_ids.add(word_id)

        def register_quiz_word():
            response = api_post(
                f"{BASE_URL}/review/start/{word_id}",
                headers=api_headers(),
                timeout=12
            )
            response.raise_for_status()
            return response.json()

        def register_success(data, vocabulary_id=word_id):
            quiz_start_pending_ids.discard(vocabulary_id)
            quiz_started_ids.add(vocabulary_id)
            print("QUIZ REVIEW START:", data)

        def register_error(exc, vocabulary_id=word_id):
            quiz_start_pending_ids.discard(vocabulary_id)
            print("Quiz Review start error:", exc)

        run_in_background(
            register_quiz_word,
            register_success,
            register_error
        )
    # ==========================================
    # TÍNH ĐIỂM VÀ LƯU TỪ TRẢ LỜI SAI
    # ==========================================
    if is_correct:
        quiz_score += 1
    else:
        quiz_wrong_words.append(question)

        if (
            question.get("_quiz_source") == "library"
            and type(word_id) is int
        ):
            wrong_ids = (
                LOCAL_DATA
                .setdefault("wrong_words_by_user", {})
                .setdefault(current_user_key(), [])
            )

            if word_id not in wrong_ids:
                wrong_ids.append(word_id)
                save_local_data()

    # ==========================================
    # ĐỔI MÀU ĐÁP ÁN VÀ KHÓA CÁC NÚT
    # ==========================================
    for option, button in answer_buttons.items():
        button.configure(
            state="disabled",
            hover=False
        )

        if str(option).strip() == correct:
            button.configure(
                fg_color="#16A34A",
                hover_color="#16A34A",
                text_color="#FFFFFF",
                border_color="#16A34A"
            )

        elif str(option).strip() == str(selected).strip():
            button.configure(
                fg_color="#DC2626",
                hover_color="#DC2626",
                text_color="#FFFFFF",
                border_color="#DC2626"
            )

    # ==========================================
    # THÔNG BÁO KẾT QUẢ
    # ==========================================
    if is_correct:
        feedback_label.configure(
            text="✓ Correct! Well done!",
            text_color="#16A34A"
        )
    else:
        feedback_label.configure(
            text=f"✕ Incorrect! Correct answer: {correct}",
            text_color="#DC2626"
        )

    # ==========================================
    # TỰ ĐỘNG CHUYỂN CÂU SAU 1 GIÂY
    # ==========================================
    def next_question():
        global quiz_index

        quiz_index += 1
        show_quiz_question()

    app.after(1000, next_question)

def show_quiz_result():
    clear_content()

    total = len(quiz_words)
    percentage = round((quiz_score / total) * 100) if total else 0
    wrong_count = total - quiz_score

    page_header(
        "QUIZ COMPLETED!",
        f"Results for {quiz_source_name}"
    )

    result_card = ctk.CTkFrame(
        content_frame,
        fg_color=CARD,
        corner_radius=18
    )
    result_card.pack(fill="x", padx=40, pady=20)

    ctk.CTkLabel(
        result_card,
        text=f"{quiz_score} / {total}",
        font=("Arial", 38, "bold"),
        text_color=GREEN
    ).pack(pady=(25, 8))

    ctk.CTkLabel(
        result_card,
        text=f"You answered {percentage}% correctly.",
        font=("Arial", 17),
        text_color=TEXT
    ).pack(pady=5)

    ctk.CTkLabel(
        result_card,
        text=f"Correct: {quiz_score}     Incorrect: {wrong_count}",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(pady=(5, 25))

    # Hiển thị các từ trả lời sai.
    if quiz_wrong_words:
        ctk.CTkLabel(
            content_frame,
            text="WORDS TO REVIEW",
            font=("Arial", 17, "bold"),
            text_color=TEXT
        ).pack(anchor="w", padx=40, pady=(10, 5))

        wrong_frame = ctk.CTkScrollableFrame(
            content_frame,
            fg_color="transparent",
            height=150
        )
        wrong_frame.pack(fill="x", padx=40, pady=5)

        for item in quiz_wrong_words:
            ctk.CTkLabel(
                wrong_frame,
                text=(
                    f"{item.get('word', '')}  —  "
                    f"{item.get('meaning', '')}"
                ),
                font=("Arial", 14),
                text_color=TEXT,
                anchor="w",
                wraplength=650
            ).pack(fill="x", pady=5)

    buttons = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    buttons.pack(fill="x", padx=40, pady=20)

    def try_again():
        load_quiz_words(
            quiz_mode,
            quiz_source_id,
            quiz_topic_id,
            quiz_question_limit
        )

    ctk.CTkButton(
        buttons,
        text="TRY AGAIN",
        height=44,
        command=try_again
    ).pack(side="left", expand=True, fill="x", padx=(0, 8))

    ctk.CTkButton(
        buttons,
        text="BACK TO QUIZ MENU",
        height=44,
        fg_color=NAVY_LIGHT,
        command=show_quiz_menu
    ).pack(side="left", expand=True, fill="x", padx=(8, 0))


# ==================================================
# 9.2 LEARN MODE (TYPE THE ENGLISH WORD)
# ==================================================

def start_learn_mode():
    global learn_words, learn_index, learn_score

    try:
        response = api_get(
            f"{BASE_URL}/vocabulary/",
            params={"skip": 0, "limit": 500},
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()

        learn_words = [
            item for item in extract_list(response.json())
            if item.get("word") and item.get("meaning")
        ]

        if not learn_words:
            messagebox.showinfo("Learn Mode", "There are no vocabulary words available.")
            return

        random.shuffle(learn_words)
        learn_index = 0
        learn_score = 0
        show_learn_question()

    except Exception as e:
        messagebox.showerror("Learn Mode Error", str(e))


def show_learn_question():
    clear_content()

    if learn_index >= len(learn_words):
        total = len(learn_words)
        percent = round(learn_score / total * 100) if total else 0

        ctk.CTkLabel(
            content_frame,
            text="LEARNING SESSION COMPLETED",
            font=("Arial", 27, "bold"),
            text_color=GREEN
        ).pack(pady=(75, 15))

        ctk.CTkLabel(
            content_frame,
            text=f"{learn_score} / {total} correct",
            font=("Arial", 34, "bold"),
            text_color=BLUE
        ).pack(pady=10)

        ctk.CTkLabel(
            content_frame,
            text=f"Accuracy: {percent}%",
            font=("Arial", 16),
            text_color=TEXT
        ).pack(pady=5)

        ctk.CTkButton(
            content_frame, text="TRY AGAIN", command=start_learn_mode
        ).pack(pady=15)

        ctk.CTkButton(
            content_frame,
            text="BACK TO DASHBOARD",
            fg_color="transparent",
            text_color=BLUE,
            border_width=1,
            border_color=BLUE,
            command=show_dashboard
        ).pack(pady=5)
        return

    item = learn_words[learn_index]

    ctk.CTkLabel(
        content_frame,
        text="LEARN MODE",
        font=("Arial", 27, "bold"),
        text_color=NAVY
    ).pack(pady=(35, 5))

    ctk.CTkLabel(
        content_frame,
        text=f"Question {learn_index + 1} / {len(learn_words)}    |    Score: {learn_score}",
        font=("Arial", 13),
        text_color=MUTED
    ).pack(pady=(0, 20))

    prompt = ctk.CTkFrame(content_frame, fg_color=WHITE, corner_radius=16)
    prompt.pack(fill="x", padx=55, pady=10)

    ctk.CTkLabel(
        prompt,
        text="Type the English word for:",
        font=("Arial", 13),
        text_color=MUTED
    ).pack(pady=(25, 8))

    ctk.CTkLabel(
        prompt,
        text=str(item.get("meaning", "")),
        font=("Arial", 25, "bold"),
        text_color=BLUE,
        wraplength=650
    ).pack(padx=20, pady=(5, 25))

    answer_entry = ctk.CTkEntry(
        content_frame,
        height=48,
        width=420,
        placeholder_text="Type the English word..."
    )
    answer_entry.pack(pady=15)
    answer_entry.focus_set()

    feedback = ctk.CTkLabel(
        content_frame,
        text="",
        font=("Arial", 13),
        text_color=MUTED
    )
    feedback.pack(pady=5)

    def check_answer():
        global learn_score

        answer = answer_entry.get().strip().casefold()
        correct = str(item.get("word", "")).strip().casefold()

        if not answer:
            feedback.configure(text="Please type an answer first.", text_color=RED)
            return

        if answer == correct:
            learn_score += 1
            feedback.configure(text="Correct! Great job.", text_color=GREEN)
        else:
            feedback.configure(
                text=f"Correct answer: {item.get('word', '')}",
                text_color=RED
            )

        next_button.configure(state="normal")
        check_button.configure(state="disabled")

    def next_question():
        global learn_index
        learn_index += 1
        show_learn_question()

    check_button = ctk.CTkButton(
        content_frame,
        text="CHECK ANSWER",
        width=210,
        height=43,
        command=check_answer
    )
    check_button.pack(pady=8)

    next_button = ctk.CTkButton(
        content_frame,
        text="NEXT WORD",
        width=210,
        height=43,
        fg_color=GREEN,
        hover_color="#146C43",
        state="disabled",
        command=next_question
    )
    next_button.pack(pady=5)

    answer_entry.bind("<Return>", lambda event: check_answer())



# ==================================================
# 10. SPACED REPETITION REVIEW CENTER
# ==================================================

def show_review():
    global review_words, review_index, review_results

    set_active_nav("Review")
    clear_content()

    review_index = 0
    review_results = {
        "Forgot": [],
        "Hard": [],
        "Good": [],
        "Easy": []
    }

    page_header(
        "Vocabulary Review",
        "Review your words and check how well you remember them."
    )

    loading = ctk.CTkLabel(
        content_frame,
        text="Loading your review words...",
        font=("Arial", 15),
        text_color=MUTED
    )
    loading.pack(pady=60)

    def load_review_words():
        response = api_get(
            f"{BASE_URL}/review/due",
            headers=api_headers(),
            timeout=15
        )
        response.raise_for_status()
        return extract_list(response.json())

    def display_review_words(words):
        global review_words

        loading.destroy()
        review_words = words

        if not review_words:
            panel = ctk.CTkFrame(
                content_frame,
                fg_color=WHITE,
                corner_radius=18
            )
            panel.pack(fill="x", padx=35, pady=45)

            ctk.CTkLabel(
                panel,
                text="You're all caught up!",
                font=("Arial", 25, "bold"),
                text_color=GREEN
            ).pack(pady=(30, 10))

            ctk.CTkLabel(
                panel,
                text="No words are due for review right now.",
                font=("Arial", 14),
                text_color=MUTED
            ).pack(pady=5)

            ctk.CTkButton(
                panel,
                text="BACK TO DASHBOARD",
                command=show_dashboard
            ).pack(pady=25)

            return

        show_review_card()

    def review_error(exc):
        loading.destroy()
        messagebox.showerror("Review Error", str(exc))

    run_in_background(
        load_review_words,
        display_review_words,
        review_error
    )


def show_review_card():
    global review_started_ids

    clear_content()

    if review_index >= len(review_words):
        show_review_result()
        return

    item = review_words[review_index]
    word_data = item.get("vocabulary", item)

    word_id = item.get(
        "vocabulary_id",
        word_data.get("id")
    )

    word_text = word_data.get("word", "Unknown")
    meaning = word_data.get("meaning", "No meaning")

    if word_id is not None and word_id not in review_started_ids:
        try:
            response = api_post(
                f"{BASE_URL}/review/start/{word_id}",
                headers=api_headers(),
                timeout=12
            )
            response.raise_for_status()
            review_started_ids.add(word_id)

        except Exception as exc:
            print("Review start error:", exc)

    page_header(
        "Vocabulary Review",
        "Choose the level that best describes your memory."
    )

    # Progress
    progress_area = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    progress_area.pack(fill="x", padx=45, pady=(20, 10))

    progress_value = (review_index + 1) / len(review_words)

    ctk.CTkLabel(
        progress_area,
        text=f"WORD {review_index + 1} / {len(review_words)}",
        font=("Arial", 12, "bold"),
        text_color=MUTED
    ).pack(anchor="w", pady=(0, 8))

    progress = ctk.CTkProgressBar(
        progress_area,
        height=9,
        progress_color=BLUE
    )
    progress.pack(fill="x")
    progress.set(progress_value)

    # Word card
    card = ctk.CTkFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=20,
        border_width=1,
        border_color="#E2E8F0"
    )
    card.pack(fill="x", padx=45, pady=20)

    ctk.CTkLabel(
        card,
        text=word_text,
        font=("Arial", 36, "bold"),
        text_color=BLUE
    ).pack(pady=(35, 12))

    ctk.CTkLabel(
        card,
        text=meaning,
        font=("Arial", 21),
        text_color=TEXT,
        wraplength=650
    ).pack(pady=(0, 35))

    ctk.CTkLabel(
        content_frame,
        text="How well did you remember this word?",
        font=("Arial", 16, "bold"),
        text_color=NAVY
    ).pack(pady=(10, 12))

    button_frame = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    button_frame.pack(pady=(0, 25))

    choices = [
        ("Forgot", 0, RED),
        ("Hard", 3, "#D99020"),
        ("Good", 4, GREEN),
        ("Easy", 5, BLUE)
    ]

    for label, quality, color in choices:
        ctk.CTkButton(
            button_frame,
            text=label,
            width=115,
            height=46,
            corner_radius=10,
            fg_color=color,
            hover_color=color,
            font=("Arial", 13, "bold"),
            command=lambda q=quality, wid=word_id, name=label:
                submit_review(wid, q, name)
        ).pack(side="left", padx=6)


def submit_review(word_id, quality, level=None):
    global review_index

    if word_id is None:
        messagebox.showerror(
            "Review Error",
            "Vocabulary ID is missing."
        )
        return

    try:
        response = api_post(
            f"{BASE_URL}/review/",
            headers=api_headers(),
            json={
                "vocabulary_id": word_id,
                "quality": quality
            },
            timeout=15
        )

        response.raise_for_status()

        # Chỉ thêm vào nhóm sau khi API Review thành công.
        if level is None:
            level = {
                0: "Forgot",
                3: "Hard",
                4: "Good",
                5: "Easy"
            }.get(quality, "Good")

        item = review_words[review_index]
        word_data = item.get("vocabulary", item)

        review_results[level].append(word_data)

        review_index += 1
        show_review_card()

    except Exception as exc:
        messagebox.showerror("Review Error", str(exc))


# ==================================================
# REVIEW RESULT
# ==================================================

def show_review_result():
    clear_content()

    page_header(
        "Review Results",
        "Your vocabulary review summary."
    )

    total = sum(len(items) for items in review_results.values())

    ctk.CTkLabel(
        content_frame,
        text="Review Completed!",
        font=("Arial", 28, "bold"),
        text_color=NAVY
    ).pack(pady=(25, 5))

    ctk.CTkLabel(
        content_frame,
        text=f"You reviewed {total} words.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(pady=(0, 20))

    colors = {
        "Forgot": RED,
        "Hard": "#D99020",
        "Good": GREEN,
        "Easy": BLUE
    }

    backgrounds = {
        "Forgot": "#FCE7E9",
        "Hard": "#FFF3DC",
        "Good": "#E2F6EA",
        "Easy": "#E5EEFF"
    }

    cards = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    cards.pack(fill="x", padx=30, pady=10)

    for column in range(2):
        cards.grid_columnconfigure(column, weight=1)

    for index, level in enumerate(
        ["Forgot", "Hard", "Good", "Easy"]
    ):
        words = review_results[level]
        count = len(words)

        card = ctk.CTkFrame(
            cards,
            fg_color=WHITE,
            corner_radius=15,
            border_width=1,
            border_color="#E2E8F0",
            cursor="hand2"
        )
        card.grid(
            row=index // 2,
            column=index % 2,
            sticky="nsew",
            padx=7,
            pady=7
        )

        ctk.CTkLabel(
            card,
            text=str(count),
            font=("Arial", 30, "bold"),
            text_color=colors[level]
        ).pack(pady=(17, 2))

        ctk.CTkLabel(
            card,
            text=level,
            font=("Arial", 16, "bold"),
            text_color=NAVY
        ).pack(pady=(0, 4))

        ctk.CTkLabel(
            card,
            text="Click to view words",
            font=("Arial", 11),
            text_color=MUTED
        ).pack(pady=(0, 15))

        card.bind(
            "<Button-1>",
            lambda event, name=level: show_review_group(name)
        )

        for child in card.winfo_children():
            child.bind(
                "<Button-1>",
                lambda event, name=level: show_review_group(name)
            )

    difficult_count = (
        len(review_results["Forgot"])
        + len(review_results["Hard"])
    )

    recommendation = ctk.CTkFrame(
        content_frame,
        fg_color="#EFF6FF",
        corner_radius=14
    )
    recommendation.pack(fill="x", padx=38, pady=18)

    ctk.CTkLabel(
        recommendation,
        text="RECOMMENDED NEXT STEP",
        font=("Arial", 11, "bold"),
        text_color=BLUE
    ).pack(anchor="w", padx=18, pady=(14, 4))

    ctk.CTkLabel(
        recommendation,
        text=f"Practice your {difficult_count} Forgot and Hard words.",
        font=("Arial", 14),
        text_color=NAVY
    ).pack(anchor="w", padx=18, pady=(0, 14))

    ctk.CTkButton(
        content_frame,
        text="START PRACTICING",
        height=45,
        width=220,
        command=lambda: show_review_group("Forgot")
    ).pack(pady=(5, 25))

    ctk.CTkButton(
        content_frame,
        text="BACK TO DASHBOARD",
        fg_color=NAVY_LIGHT,
        command=show_dashboard
    ).pack(pady=(0, 25))


# ==================================================
# REVIEW GROUP AND PRACTICE
# ==================================================

def show_review_group(level):
    global practice_words, practice_group

    clear_content()
    practice_group = level
    practice_words = list(review_results.get(level, []))

    page_header(
        f"{level} Words",
        f"Words classified as {level} in this review session."
    )

    if not practice_words:
        ctk.CTkLabel(
            content_frame,
            text="There are no words in this group.",
            font=("Arial", 15),
            text_color=MUTED
        ).pack(pady=40)

        ctk.CTkButton(
            content_frame,
            text="BACK TO RESULTS",
            command=show_review_result
        ).pack(pady=10)

        return

    for word in practice_words:
        row = ctk.CTkFrame(
            content_frame,
            fg_color=WHITE,
            corner_radius=10
        )
        row.pack(fill="x", padx=35, pady=5)

        ctk.CTkLabel(
            row,
            text=word.get("word", "Unknown"),
            font=("Arial", 15, "bold"),
            text_color=BLUE
        ).pack(side="left", padx=15, pady=12)

        ctk.CTkLabel(
            row,
            text=word.get("meaning", ""),
            font=("Arial", 13),
            text_color=TEXT
        ).pack(side="right", padx=15)

    ctk.CTkLabel(
        content_frame,
        text="Choose a practice method",
        font=("Arial", 17, "bold"),
        text_color=NAVY
    ).pack(pady=(20, 10))

    methods = [
        ("Flashcard", "Flashcard"),
        ("Quiz", "Quiz"),
        ("Spelling", "Spelling"),
        ("Sentence", "Sentence")
    ]

    method_frame = ctk.CTkFrame(
        content_frame,
        fg_color="transparent"
    )
    method_frame.pack(pady=(0, 25))

    for label, mode in methods:
        ctk.CTkButton(
            method_frame,
            text=label,
            width=125,
            height=42,
            command=lambda m=mode: start_review_practice(level, m)
        ).pack(side="left", padx=5)


def start_review_practice(level, mode):
    global practice_words, practice_index
    global practice_mode, practice_group

    practice_group = level
    practice_mode = mode
    practice_words = list(review_results.get(level, []))
    practice_index = 0

    show_practice_question()


def show_practice_question():
    global practice_revealed

    clear_content()
    practice_revealed = False

    if practice_index >= len(practice_words):
        show_practice_complete()
        return

    word = practice_words[practice_index]
    word_text = word.get("word", "Unknown")
    meaning = word.get("meaning", "")

    page_header(
        f"{practice_mode} Practice",
        f"{practice_group} words · {practice_index + 1} / {len(practice_words)}"
    )

    card = ctk.CTkFrame(
        content_frame,
        fg_color=WHITE,
        corner_radius=18
    )
    card.pack(fill="x", padx=40, pady=25)

    ctk.CTkLabel(
        card,
        text=word_text if practice_mode != "Spelling" else meaning,
        font=("Arial", 28, "bold"),
        text_color=BLUE
    ).pack(pady=(25, 15))

    if practice_mode == "Flashcard":
        answer_label = ctk.CTkLabel(
            card,
            text="Think of the meaning, then reveal the answer.",
            font=("Arial", 15),
            text_color=MUTED
        )
        answer_label.pack(pady=10)

        def reveal_answer():
            answer_label.configure(
                text=meaning,
                text_color=NAVY
            )

        ctk.CTkButton(
            card,
            text="REVEAL ANSWER",
            command=reveal_answer
        ).pack(pady=(10, 25))

    elif practice_mode == "Quiz":
        options = [meaning]

        other_words = [
            item.get("meaning", "")
            for item in review_words
            if item.get("meaning")
            and item.get("meaning") != meaning
        ]

        random.shuffle(other_words)

        for option in other_words:
            if option not in options:
                options.append(option)
            if len(options) >= 4:
                break

        random.shuffle(options)

        feedback = ctk.CTkLabel(
            card,
            text="Choose the correct meaning.",
            font=("Arial", 13),
            text_color=MUTED
        )
        feedback.pack(pady=8)

        def check_quiz(answer):
            if answer == meaning:
                feedback.configure(
                    text="Correct! Well done.",
                    text_color=GREEN
                )
            else:
                feedback.configure(
                    text=f"Correct answer: {meaning}",
                    text_color=RED
                )

        for option in options:
            ctk.CTkButton(
                card,
                text=option,
                width=300,
                command=lambda value=option: check_quiz(value)
            ).pack(pady=4)

        ctk.CTkButton(
            card,
            text="CONTINUE",
            command=next_practice_word
        ).pack(pady=18)

        return

    elif practice_mode == "Spelling":
        answer_entry = ctk.CTkEntry(
            card,
            width=300,
            height=42,
            placeholder_text="Type the English word..."
        )
        answer_entry.pack(pady=12)

        feedback = ctk.CTkLabel(
            card,
            text="Write the English word.",
            text_color=MUTED
        )
        feedback.pack(pady=5)

        def check_spelling():
            if answer_entry.get().strip().casefold() == word_text.casefold():
                feedback.configure(
                    text="Correct! Well done.",
                    text_color=GREEN
                )
            else:
                feedback.configure(
                    text=f"Correct spelling: {word_text}",
                    text_color=RED
                )

        ctk.CTkButton(
            card,
            text="CHECK ANSWER",
            command=check_spelling
        ).pack(pady=(8, 25))

    elif practice_mode == "Sentence":
        ctk.CTkLabel(
            card,
            text=f"Write a sentence using '{word_text}'.",
            font=("Arial", 14),
            text_color=MUTED
        ).pack(pady=8)

        sentence_entry = ctk.CTkTextbox(
            card,
            width=420,
            height=100
        )
        sentence_entry.pack(pady=10)

        ctk.CTkLabel(
            card,
            text=f"Meaning: {meaning}",
            font=("Arial", 12),
            text_color=MUTED
        ).pack(pady=5)

        ctk.CTkButton(
            card,
            text="SAVE MY SENTENCE & CONTINUE",
            command=next_practice_word
        ).pack(pady=(8, 25))

    ctk.CTkButton(
        content_frame,
        text="NEXT WORD",
        width=180,
        height=42,
        command=next_practice_word
    ).pack(pady=10)


def next_practice_word():
    global practice_index

    practice_index += 1
    show_practice_question()


def show_practice_complete():
    clear_content()

    page_header(
        "Practice Completed",
        "You have finished this practice session."
    )

    ctk.CTkLabel(
        content_frame,
        text="Great work!",
        font=("Arial", 28, "bold"),
        text_color=GREEN
    ).pack(pady=(45, 10))

    ctk.CTkLabel(
        content_frame,
        text=f"You practiced {len(practice_words)} words using {practice_mode}.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(pady=8)

    ctk.CTkButton(
        content_frame,
        text="BACK TO WORD GROUP",
        command=lambda: show_review_group(practice_group)
    ).pack(pady=20)

    ctk.CTkButton(
        content_frame,
        text="BACK TO REVIEW RESULTS",
        fg_color=NAVY_LIGHT,
        command=show_review_result
    ).pack(pady=5)

# ==================================================
# 11. STATISTICS
# ==================================================

def show_statistics():
    set_active_nav("Statistics")
    clear_content()

    # Load both endpoints together in a worker so opening Statistics never
    # freezes the window while the Backend responds.
    loading = ctk.CTkLabel(
        content_frame,
        text="Loading your learning statistics...",
        font=("Arial", 14),
        text_color=MUTED
    )
    loading.pack(pady=45)

    def load_statistics_data():
        stats_response = api_get(
            f"{BASE_URL}/statistics/",
            headers=api_headers(),
            timeout=15
        )
        stats_response.raise_for_status()
        stats_data = stats_response.json()
        if not isinstance(stats_data, dict):
            raise ValueError("Invalid statistics response")

        activity_data = None
        try:
            activity_response = api_get(
                f"{BASE_URL}/statistics/activity",
                params={"days": 30},
                headers=api_headers(),
                timeout=15
            )
            activity_response.raise_for_status()
            activity_data = activity_response.json()
        except Exception as exc:
            print("Learning activity error:", exc)

        return stats_data, activity_data

    def display_statistics_data(result):
        if not loading.winfo_exists():
            return
        loading.destroy()
        stats, activity = result

        # ==========================================
        # 2. PAGE HEADER
        # ==========================================
        header = ctk.CTkFrame(
            content_frame,
            fg_color="transparent"
        )
        header.pack(fill="x", padx=30, pady=(22, 12))

        ctk.CTkLabel(
            header,
            text="Learning Statistics",
            font=("Arial", 28, "bold"),
            text_color=NAVY
        ).pack(anchor="w")

        ctk.CTkLabel(
            header,
            text="Your learning journey, activity and achievements.",
            font=("Arial", 13),
            text_color=MUTED
        ).pack(anchor="w", pady=(4, 0))

        # ==========================================
        # 3. SQUARE STATISTIC CARDS
        # ==========================================
        cards_area = ctk.CTkFrame(
            content_frame,
            fg_color="transparent"
        )
        cards_area.pack(fill="x", padx=30, pady=(5, 10))

        card_items = [
            ("Total Words", stats.get("total_words", 0), "#2563EB"),
            ("Learned Words", stats.get("learned_words", 0), "#16A34A"),
            ("New Words", stats.get("new_words", 0), "#D97706"),
            ("Due Words", stats.get("due_words", 0), "#7C3AED"),
            ("Total Reviews", stats.get("total_reviews", 0), "#0891B2")
        ]

        for label, value, accent in card_items:
            card = ctk.CTkFrame(
                cards_area,
                width=125,
                height=125,
                fg_color=WHITE,
                corner_radius=15,
                border_width=1,
                border_color="#E5EAF1"
            )
            card.pack(side="left", padx=8, pady=5)
            card.pack_propagate(False)

            ctk.CTkFrame(
                card,
                fg_color=accent,
                width=35,
                height=4,
                corner_radius=5
            ).pack(pady=(17, 10))

            ctk.CTkLabel(
                card,
                text=label,
                font=("Arial", 12, "bold"),
                text_color=MUTED,
                wraplength=110,
                justify="center"
            ).pack(padx=5, pady=(3, 7))

            try:
                display_value = f"{int(value):,}"
            except (ValueError, TypeError):
                display_value = str(value)

            ctk.CTkLabel(
                card,
                text=display_value,
                font=("Arial", 24, "bold"),
                text_color=NAVY
            ).pack(pady=(0, 5))

        # ==========================================
        # 4. LEARNING PROGRESS
        # ==========================================
        total_words = int(stats.get("total_words", 0) or 0)
        learned_words = int(stats.get("learned_words", 0) or 0)

        progress = (
            min(learned_words / total_words, 1)
            if total_words > 0 else 0
        )

        progress_card = ctk.CTkFrame(
            content_frame,
            fg_color=WHITE,
            corner_radius=14,
            border_width=1,
            border_color="#E5EAF1"
        )
        progress_card.pack(
            fill="x",
            padx=29,
            pady=(5, 13)
        )

        progress_header = ctk.CTkFrame(
            progress_card,
            fg_color="transparent"
        )
        progress_header.pack(
            fill="x",
            padx=20,
            pady=(15, 5)
        )

        ctk.CTkLabel(
            progress_header,
            text="Learning Progress",
            font=("Arial", 17, "bold"),
            text_color=NAVY
        ).pack(side="left")

        ctk.CTkLabel(
            progress_header,
            text=f"{progress * 100:.1f}%",
            font=("Arial", 19, "bold"),
            text_color=BLUE
        ).pack(side="right")

        ctk.CTkLabel(
            progress_card,
            text=f"{learned_words:,} of {total_words:,} words started",
            font=("Arial", 12),
            text_color=MUTED
        ).pack(anchor="w", padx=20, pady=(0, 8))

        progress_bar = ctk.CTkProgressBar(
            progress_card,
            height=11,
            corner_radius=8,
            progress_color=BLUE,
            fg_color="#E8EDF4"
        )
        progress_bar.pack(fill="x", padx=20, pady=(0, 17))
        progress_bar.set(progress)

        # ==========================================
        # 5. STREAK CARDS
        # ==========================================
        streak_area = ctk.CTkFrame(
            content_frame,
            fg_color="transparent"
        )
        streak_area.pack(fill="x", padx=22, pady=(2, 12))

        streak_area.grid_columnconfigure(0, weight=1)
        streak_area.grid_columnconfigure(1, weight=1)
        streak_area.grid_columnconfigure(2, weight=1)

        current_streak = activity.get("current_streak", 0) if activity else 0
        best_streak = activity.get("best_streak", 0) if activity else 0
        active_days = activity.get("active_days", 0) if activity else 0

        streak_items = [
            ("🔥", "Current Streak", current_streak, "days in a row", "#FFF7ED"),
            ("🏆", "Best Streak", best_streak, "best record", "#EFF6FF"),
            ("📅", "Active Days", active_days, "total study days", "#F0FDF4")
        ]

        for index, (emoji, label, value, subtitle, bg) in enumerate(streak_items):
            card = ctk.CTkFrame(
                streak_area,
                fg_color=bg,
                corner_radius=13,
                height=105
            )
            card.grid(
                row=0,
                column=index,
                sticky="nsew",
                padx=7
            )
            card.grid_propagate(False)

            ctk.CTkLabel(
                card,
                text=f"{emoji}  {label}",
                font=("Arial", 13, "bold"),
                text_color=TEXT
            ).pack(anchor="w", padx=14, pady=(13, 4))

            ctk.CTkLabel(
                card,
                text=str(value),
                font=("Arial", 25, "bold"),
                text_color=NAVY
            ).pack(anchor="w", padx=14)

            ctk.CTkLabel(
                card,
                text=subtitle,
                font=("Arial", 11),
                text_color=MUTED
            ).pack(anchor="w", padx=14)

        # ==========================================
        # 6. 30-DAY LEARNING ACTIVITY CHART
        # ==========================================
        chart_card = ctk.CTkFrame(
            content_frame,
            fg_color=WHITE,
            corner_radius=14,
            border_width=1,
            border_color="#E5EAF1"
        )
        chart_card.pack(
            fill="x",
            padx=29,
            pady=(3, 13)
        )

        chart_header = ctk.CTkFrame(
            chart_card,
            fg_color="transparent"
        )
        chart_header.pack(
            fill="x",
            padx=20,
            pady=(16, 2)
        )

        ctk.CTkLabel(
            chart_header,
            text="Learning Activity",
            font=("Arial", 17, "bold"),
            text_color=NAVY
        ).pack(side="left")

        ctk.CTkLabel(
            chart_header,
            text="LAST 30 DAYS",
            font=("Arial", 10, "bold"),
            text_color=BLUE
        ).pack(side="right")

        if activity is not None:
            daily_data = activity.get("daily_activity", [])
            max_reviews = max(
                [item.get("reviews", 0) for item in daily_data] or [0]
            )

            chart_area = ctk.CTkFrame(
                chart_card,
                fg_color="transparent",
                height=150
            )
            chart_area.pack(fill="x", padx=16, pady=(8, 5))
            chart_area.pack_propagate(False)

            for col in range(max(len(daily_data), 1)):
                chart_area.grid_columnconfigure(col, weight=1)

            for index, item in enumerate(daily_data):
                count = int(item.get("reviews", 0) or 0)
                date_text = str(item.get("date", ""))

                bar_height = (
                    max(5, int((count / max_reviews) * 88))
                    if max_reviews > 0 and count > 0
                    else 4
                )

                column = ctk.CTkFrame(
                    chart_area,
                    fg_color="transparent"
                )
                column.grid(
                    row=0,
                    column=index,
                    sticky="nsew",
                    padx=2,
                    pady=2
                )

                bar_area = ctk.CTkFrame(
                    column,
                    fg_color="transparent",
                    height=105
                )
                bar_area.pack(fill="x", expand=True)
                bar_area.pack_propagate(False)

                bar = ctk.CTkFrame(
                    bar_area,
                    fg_color=BLUE if count > 0 else "#E8EDF4",
                    corner_radius=4,
                    height=bar_height
                )
                bar.pack(side="bottom", fill="x", padx=1)

                # Chỉ hiện nhãn ngày cách nhau 5 ngày để tránh chật
                if date_text and (
                    index % 5 == 0 or index == len(daily_data) - 1
                ):
                    day_label = date_text[-2:]
                else:
                    day_label = ""

                ctk.CTkLabel(
                    column,
                    text=day_label,
                    font=("Arial", 9),
                    text_color=MUTED
                ).pack(pady=(3, 0))

            ctk.CTkLabel(
                chart_card,
                text=f"Total reviews in this period: "
                     f"{sum(item.get('reviews', 0) for item in daily_data):,}",
                font=("Arial", 11),
                text_color=MUTED
            ).pack(anchor="w", padx=20, pady=(0, 14))

        else:
            ctk.CTkLabel(
                chart_card,
                text="Activity data is not available. Please check the /statistics/activity API.",
                font=("Arial", 12),
                text_color="#DC2626",
                wraplength=650
            ).pack(anchor="w", padx=20, pady=20)

        # ==========================================
        # 7. REVIEW PERFORMANCE
        # ==========================================
        quality_card = ctk.CTkFrame(
            content_frame,
            fg_color=WHITE,
            corner_radius=14,
            border_width=1,
            border_color="#E5EAF1"
        )
        quality_card.pack(
            fill="x",
            padx=29,
            pady=(2, 13)
        )

        ctk.CTkLabel(
            quality_card,
            text="Review Performance",
            font=("Arial", 17, "bold"),
            text_color=NAVY
        ).pack(anchor="w", padx=20, pady=(15, 10))

        quality_data = (
            activity.get("quality_counts", {})
            if activity else {}
        )

        quality_items = [
            ("Forgot", "#DC2626"),
            ("Hard", "#D97706"),
            ("Good", "#16A34A"),
            ("Easy", "#2563EB")
        ]

        quality_area = ctk.CTkFrame(
            quality_card,
            fg_color="transparent"
        )
        quality_area.pack(fill="x", padx=13, pady=(0, 15))

        for col in range(4):
            quality_area.grid_columnconfigure(col, weight=1)

        for index, (label, color) in enumerate(quality_items):
            value = quality_data.get(label, 0)

            item_card = ctk.CTkFrame(
                quality_area,
                fg_color="#F8FAFC",
                corner_radius=10
            )
            item_card.grid(
                row=0,
                column=index,
                sticky="nsew",
                padx=5
            )

            ctk.CTkLabel(
                item_card,
                text=label,
                font=("Arial", 12, "bold"),
                text_color=color
            ).pack(pady=(10, 3))

            ctk.CTkLabel(
                item_card,
                text=str(value),
                font=("Arial", 21, "bold"),
                text_color=TEXT
            ).pack(pady=(0, 10))

        # ==========================================
        # 8. ACHIEVEMENTS
        # ==========================================
        achievement_card = ctk.CTkFrame(
            content_frame,
            fg_color=WHITE,
            corner_radius=14,
            border_width=1,
            border_color="#E5EAF1"
        )
        achievement_card.pack(
            fill="x",
            padx=29,
            pady=(2, 25)
        )

        ctk.CTkLabel(
            achievement_card,
            text="Achievements",
            font=("Arial", 17, "bold"),
            text_color=NAVY
        ).pack(anchor="w", padx=20, pady=(16, 3))

        ctk.CTkLabel(
            achievement_card,
            text="Keep learning to unlock more achievements.",
            font=("Arial", 12),
            text_color=MUTED
        ).pack(anchor="w", padx=20, pady=(0, 12))

        achievements = (
            activity.get("achievements", [])
            if activity else []
        )

        if achievements:
            achievement_area = ctk.CTkFrame(
                achievement_card,
                fg_color="transparent"
            )
            achievement_area.pack(fill="x", padx=14, pady=(0, 15))

            for col in range(2):
                achievement_area.grid_columnconfigure(col, weight=1)

            for index, item in enumerate(achievements):
                row = index // 2
                col = index % 2

                unlocked = item.get("unlocked", False)
                current = item.get("progress", 0)
                target = max(item.get("target", 1), 1)
                ratio = min(current / target, 1)

                achievement = ctk.CTkFrame(
                    achievement_area,
                    fg_color="#F0FDF4" if unlocked else "#F8FAFC",
                    corner_radius=11,
                    border_width=1,
                    border_color="#BBF7D0" if unlocked else "#E5EAF1"
                )
                achievement.grid(
                    row=row,
                    column=col,
                    sticky="nsew",
                    padx=6,
                    pady=6
                )

                title_row = ctk.CTkFrame(
                    achievement,
                    fg_color="transparent"
                )
                title_row.pack(fill="x", padx=12, pady=(11, 3))

                ctk.CTkLabel(
                    title_row,
                    text=("🏆 " if unlocked else "🔒 ") + item.get("title", "Achievement"),
                    font=("Arial", 13, "bold"),
                    text_color=NAVY
                ).pack(side="left")

                ctk.CTkLabel(
                    title_row,
                    text="UNLOCKED" if unlocked else "LOCKED",
                    font=("Arial", 9, "bold"),
                    text_color="#16A34A" if unlocked else MUTED
                ).pack(side="right")

                ctk.CTkLabel(
                    achievement,
                    text=item.get("description", ""),
                    font=("Arial", 11),
                    text_color=MUTED
                ).pack(anchor="w", padx=12, pady=(0, 7))

                achievement_progress = ctk.CTkProgressBar(
                    achievement,
                    height=7,
                    progress_color="#16A34A" if unlocked else BLUE,
                    fg_color="#E2E8F0"
                )
                achievement_progress.pack(
                    fill="x",
                    padx=12,
                    pady=(0, 5)
                )
                achievement_progress.set(ratio)

                ctk.CTkLabel(
                    achievement,
                    text=f"{current} / {target}",
                    font=("Arial", 10),
                    text_color=MUTED
                ).pack(anchor="e", padx=12, pady=(0, 9))

        else:
            ctk.CTkLabel(
                achievement_card,
                text="Achievement data is not available.",
                font=("Arial", 12),
                text_color=MUTED
            ).pack(anchor="w", padx=20, pady=15)



    def statistics_error(exc):
        if loading.winfo_exists():
            loading.destroy()
        messagebox.showerror("Statistics Error", str(exc))

    run_in_background(
        load_statistics_data,
        display_statistics_data,
        statistics_error
    )

# ==================================================
# 12. LOGOUT
# ==================================================

def logout():
    global token

    token = None
    with _http_cache_lock:
        _http_cache.clear()
    show_login()


# ==================================================
# 13. LOGIN SCREEN
# ==================================================

def show_login():
    clear_window()
    create_login_screen()


def create_login_screen():
    global email_entry, password_entry, login_button

    app.configure(fg_color=BACKGROUND)

    main_frame = ctk.CTkFrame(
        app,
        fg_color="transparent",
        corner_radius=0
    )
    main_frame.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=25
    )

    # LEFT BRANDING PANEL
    left_panel = ctk.CTkFrame(
        main_frame,
        fg_color=NAVY,
        corner_radius=22,
        width=460
    )
    left_panel.pack(
        side="left",
        fill="both",
        expand=True,
        padx=(0, 12)
    )
    left_panel.pack_propagate(False)

    brand_header = ctk.CTkFrame(
        left_panel,
        fg_color="transparent"
    )
    brand_header.pack(anchor="w", padx=40, pady=(50, 35))

    create_logo(brand_header, 60).pack(side="left", padx=(0, 15))

    ctk.CTkLabel(
        brand_header,
        text="ENGLISH\nVOCABULARY",
        font=("Arial", 18, "bold"),
        text_color=WHITE,
        justify="left"
    ).pack(side="left")

    ctk.CTkLabel(
        left_panel,
        text="Learn smarter.\nRemember longer.",
        font=("Arial", 35, "bold"),
        text_color=WHITE,
        justify="left"
    ).pack(anchor="w", padx=40, pady=(15, 15))

    ctk.CTkLabel(
        left_panel,
        text=(
            "Build your English vocabulary every day\n"
            "with a smarter way to learn and review."
        ),
        font=("Arial", 14),
        text_color="#CBD5E1",
        justify="left"
    ).pack(anchor="w", padx=40, pady=(0, 30))

    features = [
        ("01", "Learn new words", "Expand your vocabulary"),
        ("02", "Smart flashcards", "Remember words effectively"),
        ("03", "Spaced repetition", "Review at the right time")
    ]

    for number, title, description in features:
        feature = ctk.CTkFrame(
            left_panel,
            fg_color=NAVY_LIGHT,
            corner_radius=12
        )
        feature.pack(fill="x", padx=30, pady=7)

        ctk.CTkLabel(
            feature,
            text=number,
            font=("Arial", 17, "bold"),
            text_color="#60A5FA",
            width=45
        ).pack(side="left", padx=(12, 5), pady=14)

        text_frame = ctk.CTkFrame(
            feature,
            fg_color="transparent"
        )
        text_frame.pack(side="left", padx=5, pady=10)

        ctk.CTkLabel(
            text_frame,
            text=title,
            font=("Arial", 14, "bold"),
            text_color=WHITE
        ).pack(anchor="w")

        ctk.CTkLabel(
            text_frame,
            text=description,
            font=("Arial", 12),
            text_color="#CBD5E1"
        ).pack(anchor="w", pady=(2, 0))

    ctk.CTkLabel(
        left_panel,
        text="ENGLISH VOCABULARY LEARNING SOFTWARE",
        font=("Arial", 10, "bold"),
        text_color="#94A3B8"
    ).pack(side="bottom", pady=22)

    # RIGHT LOGIN PANEL
    right_panel = ctk.CTkFrame(
        main_frame,
        fg_color=WHITE,
        corner_radius=22,
        width=520
    )
    right_panel.pack(
        side="right",
        fill="both",
        expand=True,
        padx=(12, 0)
    )
    right_panel.pack_propagate(False)

    form_frame = ctk.CTkFrame(
        right_panel,
        fg_color="transparent",
        width=350
    )
    form_frame.pack(expand=True, padx=35)

    ctk.CTkLabel(
        form_frame,
        text="Welcome back!",
        font=("Arial", 31, "bold"),
        text_color=NAVY
    ).pack(anchor="w", pady=(0, 8))

    ctk.CTkLabel(
        form_frame,
        text="Sign in to continue your learning journey.",
        font=("Arial", 14),
        text_color=MUTED
    ).pack(anchor="w", pady=(0, 35))

    ctk.CTkLabel(
        form_frame,
        text="EMAIL ADDRESS",
        font=("Arial", 12, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(0, 8))

    email_entry = ctk.CTkEntry(
        form_frame,
        width=350,
        height=48,
        corner_radius=10,
        border_width=1,
        border_color="#CBD5E1",
        fg_color="#F8FAFC",
        text_color=NAVY,
        placeholder_text="Enter your email",
        font=("Arial", 14)
    )
    email_entry.pack(fill="x", pady=(0, 20))

    ctk.CTkLabel(
        form_frame,
        text="PASSWORD",
        font=("Arial", 12, "bold"),
        text_color=TEXT
    ).pack(anchor="w", pady=(0, 8))

    
    password_frame = ctk.CTkFrame(
        form_frame,
        fg_color="transparent"
    )
    password_frame.pack(fill="x", pady=(0, 5))

    # Trạng thái ban đầu: mật khẩu đang được ẩn
    password_visible = False

    password_entry = ctk.CTkEntry(
    password_frame,
    height=48,
    corner_radius=10,
    border_width=1,
    border_color="#CBD5E1",
    fg_color="#F8FAFC",
    text_color=NAVY,
    placeholder_text="Enter your password",
    font=("Arial", 14)
)

    password_entry.pack(side="left", fill="x", expand=True)

    # Lấy Entry thật bên trong CustomTkinter
    password_entry._entry.configure(show="*")

    # Ép ô nhập mật khẩu ẩn ký tự ngay từ đầu
    password_entry.configure(show="*")
    password_entry.pack(side="left", fill="x", expand=True)

    password_visible = False

    password_visible = False

    def toggle_password():
        nonlocal password_visible

        if password_visible:
            password_entry._entry.configure(show="*")
            eye_button.configure(text="👁")
            password_visible = False
        else:
            password_entry._entry.configure(show="")
            eye_button.configure(text="🙈")
            password_visible = True

    eye_button = ctk.CTkButton(
        password_frame,
        text="👁",
        width=45,
        height=48,
        corner_radius=10,
        fg_color="#F8FAFC",
        hover_color="#E8EDF5",
        text_color=NAVY,
        command=toggle_password
    )
    eye_button.pack(side="right", padx=(5, 0))
    # FORGOT PASSWORD
    ctk.CTkButton(
        form_frame,
        text="Forgot Password?",
        width=150,
        height=28,
        fg_color="transparent",
        hover_color="#EFF6FF",
        text_color=BLUE,
        font=("Arial", 12, "bold"),
        anchor="e",
        command=open_forgot_password_window
    ).pack(anchor="e", pady=(0, 15))


    login_button = ctk.CTkButton(
        form_frame,
        text="SIGN IN",
        width=350,
        height=50,
        corner_radius=10,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        font=("Arial", 15, "bold"),
        command=login
    )
    login_button.pack(fill="x", pady=(0, 15))

    ctk.CTkButton(
        form_frame,
        text="CREATE NEW ACCOUNT",
        width=350,
        height=48,
        corner_radius=10,
        fg_color=WHITE,
        hover_color="#EFF6FF",
        border_width=1,
        border_color=BLUE,
        text_color=BLUE,
        font=("Arial", 14, "bold"),
        command=open_register_window
    ).pack(fill="x")

    ctk.CTkLabel(
        form_frame,
        text="Your learning journey starts here.",
        font=("Arial", 12),
        text_color="#94A3B8"
    ).pack(pady=(28, 0))

    password_entry.bind("<Return>", lambda event: login())


# ==================================================
# 14. REGISTER AND EMAIL VERIFICATION
# ==================================================

def open_register_window():

    register_window = ctk.CTkToplevel(app)
    register_window.title("Create Account")

    window_width = 520
    window_height = 540

    screen_width = register_window.winfo_screenwidth()
    screen_height = register_window.winfo_screenheight()

    x = (screen_width - window_width) // 2
    y = max(0, (screen_height - window_height) // 2)

    register_window.geometry(
        f"{window_width}x{window_height}+{x}+{y}"
    )

    register_window.resizable(False, False)
    register_window.configure(fg_color=BACKGROUND)
    register_window.grab_set()

    # HEADER
    header = ctk.CTkFrame(
        register_window,
        fg_color=NAVY,
        corner_radius=0,
        height=105
    )
    header.pack(fill="x")
    header.pack_propagate(False)

    header_logo = ctk.CTkFrame(
        header,
        fg_color="transparent"
    )
    header_logo.pack(pady=(12, 3))

    create_logo(header_logo, 36).pack(side="left", padx=8)

    ctk.CTkLabel(
        header_logo,
        text="ENGLISH VOCABULARY",
        font=("Arial", 16, "bold"),
        text_color=WHITE
    ).pack(side="left")

    ctk.CTkLabel(
        header,
        text="Create your account",
        font=("Arial", 21, "bold"),
        text_color=WHITE
    ).pack(pady=2)

    ctk.CTkLabel(
        header,
        text="Start learning English vocabulary today",
        font=("Arial", 11),
        text_color="#CBD5E1"
    ).pack()

    # FORM
    form_frame = ctk.CTkFrame(
        register_window,
        fg_color=WHITE,
        corner_radius=18
    )
    form_frame.pack(
        fill="both",
        expand=True,
        padx=22,
        pady=8
    )

    inner_frame = ctk.CTkFrame(
        form_frame,
        fg_color="transparent"
    )
    inner_frame.pack(
        fill="x",
        padx=28,
        pady=10
    )

    # Tạo từng nhóm gồm label và entry.
    # Khi ẩn nhóm, cả label và entry đều biến mất.
    def create_field_group(label_text, placeholder, show=None):

        group = ctk.CTkFrame(
            inner_frame,
            fg_color="transparent"
        )
        group.pack(fill="x", pady=4)

        ctk.CTkLabel(
            group,
            text=label_text,
            font=("Arial", 11, "bold"),
            text_color=TEXT
        ).pack(anchor="w", pady=(2, 3))

        entry = ctk.CTkEntry(
            group,
            height=38,
            corner_radius=9,
            border_width=1,
            border_color="#CBD5E1",
            fg_color="#F8FAFC",
            text_color=NAVY,
            placeholder_text=placeholder,
            font=("Arial", 12),
            show=show
        )
        entry.pack(fill="x")

        return group, entry

    # FULL NAME
    full_name_group, full_name_entry = create_field_group(
        "FULL NAME",
        "Enter your full name"
    )

    # EMAIL
    email_group, register_email_entry = create_field_group(
        "EMAIL ADDRESS",
        "Enter your email address"
    )

    # PASSWORD
    password_group, register_password_entry = create_field_group(
        "PASSWORD",
        "At least 8 characters",
        show="*"
    )

    # OTP
    otp_label = ctk.CTkLabel(
        inner_frame,
        text="EMAIL VERIFICATION CODE",
        font=("Arial", 11, "bold"),
        text_color=TEXT
    )

    otp_entry = ctk.CTkEntry(
        inner_frame,
        height=42,
        corner_radius=9,
        border_width=1,
        border_color="#CBD5E1",
        fg_color="#F8FAFC",
        text_color=NAVY,
        placeholder_text="Enter the 6-digit OTP",
        font=("Arial", 13)
    )

    status_label = ctk.CTkLabel(
        inner_frame,
        text="An OTP will be sent to your email address.",
        font=("Arial", 11),
        text_color=MUTED,
        wraplength=380
    )
    status_label.pack(pady=9)

    # REGISTER
    def register():

        full_name = full_name_entry.get().strip()
        email = register_email_entry.get().strip()
        password = register_password_entry.get()

        if not full_name or not email or not password:
            status_label.configure(
                text="Please fill in all information.",
                text_color=RED
            )
            return

        if len(password) < 8:
            status_label.configure(
                text="Password must contain at least 8 characters.",
                text_color=RED
            )
            return

        register_button.configure(
            state="disabled",
            text="REGISTERING..."
        )

        register_window.update_idletasks()

        try:
            response = api_post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": full_name,
                    "email": email,
                    "password": password
                },
                timeout=30
            )

            if response.status_code in (200, 201):

                # Lưu email để sử dụng khi xác thực OTP
                registered_email = email

                # Ẩn toàn bộ 3 nhóm thông tin đăng ký
                full_name_group.pack_forget()
                email_group.pack_forget()
                password_group.pack_forget()

                # Cập nhật thông báo
                status_label.configure(
                    text=f"OTP sent to {registered_email}.\nPlease check your email.",
                    text_color=GREEN
                )

                # Ẩn nút đăng ký
                register_button.pack_forget()

                # Hiện ô OTP
                otp_label.pack(
                    anchor="w",
                    pady=(15, 5)
                )

                otp_entry.pack(
                    fill="x",
                    pady=(0, 8)
                )

                # Hiện nút xác thực
                verify_button.pack(
                    fill="x",
                    pady=(10, 0)
                )

                # Đổi tiêu đề cửa sổ
                register_window.title("Verify Email")

                register_window.update_idletasks()

            else:
                status_label.configure(
                    text=get_error_message(response),
                    text_color=RED
                )

                register_button.configure(
                    state="normal",
                    text="CREATE ACCOUNT"
                )

        except requests.exceptions.RequestException as e:

            status_label.configure(
                text=f"Connection error: {e}",
                text_color=RED
            )

            register_button.configure(
                state="normal",
                text="CREATE ACCOUNT"
            )

    # VERIFY EMAIL
    def verify_email():

        email = register_email_entry.get().strip()
        otp = otp_entry.get().strip()

        if not otp:
            status_label.configure(
                text="Please enter the OTP.",
                text_color=RED
            )
            return

        verify_button.configure(
            state="disabled",
            text="VERIFYING..."
        )

        try:
            response = api_post(
                f"{BASE_URL}/auth/verify-email",
                params={
                    "email": email,
                    "otp": otp
                },
                timeout=30
            )

            if response.status_code == 200:

                status_label.configure(
                    text="Email verified successfully!\nYou can now log in.",
                    text_color=GREEN
                )

                email_entry.delete(0, "end")
                email_entry.insert(0, email)

                register_window.after(
                    1800,
                    register_window.destroy
                )

            else:
                status_label.configure(
                    text=get_error_message(response),
                    text_color=RED
                )

                verify_button.configure(
                    state="normal",
                    text="VERIFY EMAIL"
                )

        except requests.exceptions.RequestException as e:

            status_label.configure(
                text=f"Connection error: {e}",
                text_color=RED
            )

            verify_button.configure(
                state="normal",
                text="VERIFY EMAIL"
            )

    # BUTTONS
    register_button = ctk.CTkButton(
        inner_frame,
        text="CREATE ACCOUNT",
        height=42,
        corner_radius=9,
        fg_color=BLUE,
        hover_color=BLUE_HOVER,
        font=("Arial", 13, "bold"),
        command=register
    )
    register_button.pack(
        fill="x",
        pady=(10, 4)
    )

    verify_button = ctk.CTkButton(
        inner_frame,
        text="VERIFY EMAIL",
        height=45,
        corner_radius=9,
        fg_color=GREEN,
        hover_color="#146C43",
        font=("Arial", 13, "bold"),
        command=verify_email
    )

    # Enter để xác thực OTP
    otp_entry.bind("<Return>", lambda event: verify_email())


# ==================================================
# 15. RUN APPLICATION
# ==================================================

app = ctk.CTk()

app.title("English Vocabulary Learning")
app.geometry("1200x760")
app.minsize(900, 600)

# APPLICATION ICON
app_icon = tk.PhotoImage(
    master=app,
    width=32,
    height=32
)

app_icon.put("#172B4D", to=(0, 0, 32, 32))
app_icon.put("#2563EB", to=(5, 5, 27, 27))

app.iconphoto(True, app_icon)

# KEEP ICON REFERENCE
app.app_icon = app_icon

create_login_screen()

app.mainloop()
