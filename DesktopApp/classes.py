import customtkinter as ctk
import requests

import os
import json
import random
import string
from concurrent.futures import ThreadPoolExecutor, as_completed
from tkinter import messagebox

# ==================================================
# 1. CONFIGURATION
# ==================================================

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
ORANGE = "#F59E0B"

DATA_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "classes_data.json"
)

current_class = None
current_tab = "Overview"

API_BASE_URL = "http://127.0.0.1:8000"
API_HEADERS = {}

user_info = {}

content_frame = None
main_frame = None
sidebar_frame = None
class_list_frame = None
class_detail_frame = None
dashboard_stats_frame = None
dashboard_section_frame = None
classes_data = {
    "classes": []
}

# Cache dữ liệu Dashboard để tránh gọi API lặp lại
dashboard_classes = []
dashboard_member_counts = {}
dashboard_request_id = 0

# Tải dữ liệu API ở nền, không khóa giao diện
_classes_executor = ThreadPoolExecutor(
    max_workers=6,
    thread_name_prefix="ClassesWorker"
)

# ==================================================
# 2. DATA MANAGEMENT
# ==================================================

def load_classes_data():
    global classes_data

    if not os.path.exists(DATA_FILE):
        save_classes_data()
        return

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if isinstance(data, dict):
            classes_data = data

        if "classes" not in classes_data:
            classes_data["classes"] = []

    except (json.JSONDecodeError, OSError):
        classes_data = {"classes": []}


def save_classes_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as file:
            json.dump(
                classes_data,
                file,
                ensure_ascii=False,
                indent=4
            )
    except OSError as error:
        messagebox.showerror(
            "Save Error",
            str(error)
        )


def generate_class_code():
    while True:
        code = "EV" + "".join(
            random.choices(
                string.ascii_uppercase + string.digits,
                k=5
            )
        )

        exists = any(
            item.get("code") == code
            for item in classes_data["classes"]
        )

        if not exists:
            return code

# ==================================================
# 3. API CONNECTION
# ==================================================

def api_get(endpoint):
    print("\n========== API DEBUG ==========")
    print("Endpoint:", endpoint)
    print("Authorization exists:", bool(API_HEADERS.get("Authorization")))
    print("Authorization starts correctly:",
          API_HEADERS.get("Authorization", "").startswith("Bearer "))
    print("Token length:",
          len(API_HEADERS.get("Authorization", "").replace("Bearer ", "")))
    print("===============================\n")

    response = requests.get(
        f"{API_BASE_URL}{endpoint}",
        headers=API_HEADERS,
        timeout=15
    )

    print("Response status:", response.status_code)

    response.raise_for_status()
    return response.json()


def api_post(endpoint, data):
    response = requests.post(
        f"{API_BASE_URL}{endpoint}",
        json=data,
        headers=API_HEADERS,
        timeout=15
    )
    response.raise_for_status()
    return response.json()


def get_current_classes():
    try:
        data = api_get("/classes/")

        if isinstance(data, list):
            return data

        if isinstance(data, dict):
            return data.get("items", data.get("data", []))

        return []

    except requests.exceptions.RequestException as error:
        messagebox.showerror(
            "Classes API Error",
            f"Could not load classes:\n{error}"
        )
        return []


def load_class_vocabulary(class_id):
    try:
        return api_get(
            f"/classes/{class_id}/vocabulary-sets"
        )
    except requests.exceptions.RequestException as error:
        messagebox.showerror(
            "Vocabulary Error",
            f"Could not load vocabulary sets:\n{error}"
        )
        return []

def get_class_members(class_id):
    """
    Get real class members from FastAPI / Neon PostgreSQL.
    """
    if not class_id:
        return []

    data = api_get(f"/classes/{class_id}/members")

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        return data.get("items", data.get("data", []))

    return []
# ==================================================
# 3. UI HELPERS
# ==================================================

def create_label(parent, text, size=14, bold=False, color=TEXT):
    return ctk.CTkLabel(
        parent,
        text=text,
        font=(
            "Arial",
            size,
            "bold" if bold else "normal"
        ),
        text_color=color
    )


def create_button(
    parent,
    text,
    command,
    color=BLUE,
    width=130
):
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=38,
        corner_radius=9,
        fg_color=color,
        hover_color=BLUE_HOVER,
        font=("Arial", 12, "bold")
    )


def clear_frame(frame):
    if frame is not None:
        for widget in frame.winfo_children():
            widget.destroy()


# ==================================================
# 4. MAIN CLASSES DASHBOARD
# ==================================================
def show_classes(
    parent,
    user_profile=None,
    api_base_url=None,
    api_headers=None
):
    global content_frame
    global main_frame
    global sidebar_frame
    global user_info
    global API_BASE_URL
    global API_HEADERS

    content_frame = parent
    user_info = user_profile or {}

    if api_base_url:
        API_BASE_URL = api_base_url

    if api_headers:
        API_HEADERS = api_headers

    clear_frame(content_frame)

    main_frame = ctk.CTkFrame(
        content_frame,
        fg_color=BACKGROUND,
        corner_radius=0
    )
    main_frame.pack(
        fill="both",
        expand=True
    )

    build_dashboard()
# ==================================================
# 5. DASHBOARD HEADER
# ==================================================
def build_dashboard():
    global sidebar_frame
    global dashboard_request_id

    dashboard_request_id += 1
    request_id = dashboard_request_id

    clear_frame(main_frame)

    header = ctk.CTkFrame(
        main_frame,
        fg_color=WHITE,
        corner_radius=15
    )
    header.pack(
        fill="x",
        padx=25,
        pady=(22, 15)
    )

    header_left = ctk.CTkFrame(
        header,
        fg_color="transparent"
    )
    header_left.pack(
        side="left",
        padx=22,
        pady=18
    )

    create_label(
        header_left,
        "My Classes",
        27,
        True,
        NAVY
    ).pack(anchor="w")

    create_label(
        header_left,
        "Learn together. Grow together.",
        12,
        False,
        MUTED
    ).pack(anchor="w", pady=(5, 0))

    header_right = ctk.CTkFrame(
        header,
        fg_color="transparent"
    )
    header_right.pack(
        side="right",
        padx=20
    )

    create_button(
        header_right,
        "+ Create Class",
        open_create_class,
        BLUE,
        145
    ).pack(side="left", padx=5)

    create_button(
        header_right,
        "Join with Code",
        open_join_class,
        NAVY_LIGHT,
        140
    ).pack(side="left", padx=5)

    # Hiển thị khung trước, không chờ API
    build_statistics()
    build_class_list()

    create_label(
        class_list_frame,
        "Loading your classes...",
        13,
        False,
        MUTED
    ).pack(pady=25)

    def load_data():
        classes = []
        member_counts = {}

        try:
            response = requests.get(
                f"{API_BASE_URL}/classes/",
                headers=API_HEADERS,
                timeout=15
            )
            response.raise_for_status()

            data = response.json()

            if isinstance(data, list):
                classes = data
            elif isinstance(data, dict):
                classes = data.get(
                    "items",
                    data.get("data", [])
                )

        except Exception as error:
            return {
                "classes": [],
                "member_counts": {},
                "error": str(error)
            }

        # Lấy thành viên song song thay vì chờ từng lớp
        def load_members(class_item):
            class_id = class_item.get("id")

            if not class_id:
                return class_id, 0

            response = requests.get(
                f"{API_BASE_URL}/classes/{class_id}/members",
                headers=API_HEADERS,
                timeout=15
            )
            response.raise_for_status()

            members = response.json()

            if isinstance(members, dict):
                members = members.get(
                    "items",
                    members.get("data", [])
                )

            return class_id, len(members) if isinstance(members, list) else 0

        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = [
                executor.submit(load_members, item)
                for item in classes
            ]

            for future in as_completed(futures):
                try:
                    class_id, count = future.result()
                    if class_id is not None:
                        member_counts[class_id] = count
                except Exception as error:
                    print("Member loading error:", error)

        return {
            "classes": classes,
            "member_counts": member_counts,
            "error": None
        }

    def on_loaded(result):
        global dashboard_classes
        global dashboard_member_counts

        # Không cập nhật nếu người dùng đã chuyển trang
        if request_id != dashboard_request_id:
            return

        if not main_frame.winfo_exists():
            return

        dashboard_classes = result["classes"]
        dashboard_member_counts = result["member_counts"]

        if result["error"]:
            clear_frame(class_list_frame)
            create_label(
                class_list_frame,
                "Could not load classes. Please check your connection.",
                13,
                False,
                RED
            ).pack(pady=20)

            print("Classes loading error:", result["error"])
            return

        # Xóa hai khu vực cũ để tránh tạo frame trùng lặp
        if (
            dashboard_stats_frame is not None
            and dashboard_stats_frame.winfo_exists()
        ):
            dashboard_stats_frame.destroy()

        if (
            dashboard_section_frame is not None
            and dashboard_section_frame.winfo_exists()
        ):
            dashboard_section_frame.destroy()

        # Tạo lại theo đúng thứ tự
        build_statistics()
        build_class_list()

    future = _classes_executor.submit(load_data)

    def check_result():
        if request_id != dashboard_request_id:
            return

        if future.done():
            try:
                result = future.result()
                on_loaded(result)
            except Exception as error:
                print("Dashboard error:", error)
        elif main_frame.winfo_exists():
            main_frame.after(100, check_result)

    main_frame.after(100, check_result)

# ==================================================
# 6. STATISTICS
# ==================================================
def build_statistics():
    global dashboard_stats_frame
    classes = dashboard_classes
    total_members = sum(dashboard_member_counts.values())

    total_classes = len(classes)

    total_vocabulary = sum(
        len(item.get("vocabulary", []))
        for item in classes
    )

    total_assignments = sum(
        len(item.get("assignments", []))
        for item in classes
    )

    statistics = [
        ("Total Classes", total_classes, BLUE),
        ("Total Members", total_members, GREEN),
        ("Vocabulary", total_vocabulary, ORANGE),
        ("Assignments", total_assignments, NAVY_LIGHT)
    ]

    stats_frame = ctk.CTkFrame(
        main_frame,
        fg_color="transparent"
    )
    dashboard_stats_frame = stats_frame

    stats_frame.pack(
        fill="x",
        padx=20,
        pady=5
    )

    for title, value, color in statistics:
        card = ctk.CTkFrame(
            stats_frame,
            fg_color=WHITE,
            corner_radius=13,
            border_width=1,
            border_color="#E2E8F0"
        )

        card.pack(
            side="left",
            fill="both",
            expand=True,
            padx=6,
            pady=5
        )

        create_label(
            card,
            title,
            12,
            False,
            MUTED
        ).pack(
            anchor="w",
            padx=15,
            pady=(14, 3)
        )

        create_label(
            card,
            str(value),
            27,
            True,
            color
        ).pack(
            anchor="w",
            padx=15,
            pady=(0, 14)
        )
# ==================================================
# 7. CLASS LIST
# ==================================================
def build_class_list():
    global class_list_frame
    global dashboard_section_frame

    section = ctk.CTkFrame(
        main_frame,
        fg_color="transparent"
    )
    dashboard_section_frame = section

    section.pack(
    fill="x",
    expand=False,
    padx=25,
    pady=10
    )

    create_label(
        section,
        "Your Learning Groups",
        20,
        True,
        NAVY
    ).pack(
        anchor="w",
        pady=(5, 12)
    )

    class_list_frame = ctk.CTkFrame(
        section,
        fg_color="transparent",
        corner_radius=12
    )
    class_list_frame.pack(
    fill="x",
    expand=False
    )

    if not dashboard_classes:
        empty_card = ctk.CTkFrame(
            class_list_frame,
            fg_color=WHITE,
            corner_radius=15
        )
        empty_card.pack(
            fill="x",
            padx=5,
            pady=10
        )

        create_label(
            empty_card,
            "No classes yet",
            20,
            True,
            NAVY
        ).pack(pady=(30, 8))

        create_label(
            empty_card,
            "Create a class or join one using a class code.",
            13,
            False,
            MUTED
        ).pack(pady=(0, 30))

        return

    for index, class_item in enumerate(dashboard_classes):
        create_class_card(
            class_list_frame,
            class_item,
            index
        )

def create_class_card(parent, class_item, index):
    card = ctk.CTkFrame(
        parent,
        fg_color=WHITE,
        corner_radius=15,
        border_width=1,
        border_color="#E2E8F0"
    )

    card.pack(
        fill="x",
        padx=5,
        pady=8
    )

    top = ctk.CTkFrame(
        card,
        fg_color="transparent"
    )
    top.pack(
        fill="x",
        padx=18,
        pady=(15, 5)
    )

    title_area = ctk.CTkFrame(
        top,
        fg_color="transparent"
    )
    title_area.pack(side="left")

    create_label(
        title_area,
        class_item.get("name", "Untitled Class"),
        18,
        True,
        NAVY
    ).pack(anchor="w")

    create_label(
        title_area,
        class_item.get("description", "Learning group"),
        11,
        False,
        MUTED
    ).pack(anchor="w", pady=(4, 0))

    create_button(
        top,
        "Open Class",
        lambda item=class_item: open_class_detail(item),
        BLUE,
        110
    ).pack(side="right")

    info = ctk.CTkFrame(
        card,
        fg_color="transparent"
    )
    info.pack(
        fill="x",
        padx=18,
        pady=(8, 15)
    )

    members = dashboard_member_counts.get(
        class_item.get("id"),
        0
    )

    words = len(class_item.get("vocabulary", []))
    assignments = len(class_item.get("assignments", []))

    create_label(
        info,
        f"Members: {members}",
        11,
        False,
        MUTED
    ).pack(side="left", padx=(0, 22))

    create_label(
        info,
        f"Vocabulary: {words}",
        11,
        False,
        MUTED
    ).pack(side="left", padx=(0, 22))

    create_label(
        info,
        f"Assignments: {assignments}",
        11,
        False,
        MUTED
    ).pack(side="left")

    create_label(
        info,
        f"Code: {class_item.get('code', '')}",
        11,
        True,
        BLUE
    ).pack(side="right")


# ==================================================
# 8. CREATE CLASS
# ==================================================


def open_create_class():
    window = ctk.CTkToplevel(content_frame)
    window.title("Create Class")
    window.geometry("480x440")
    window.resizable(False, False)
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=18
    )
    form.pack(
        fill="both",
        expand=True,
        padx=22,
        pady=22
    )

    create_label(
        form,
        "Create New Class",
        23,
        True,
        NAVY
    ).pack(
        anchor="w",
        padx=25,
        pady=(25, 20)
    )

    create_label(
        form,
        "CLASS NAME",
        11,
        True
    ).pack(anchor="w", padx=25)

    name_entry = ctk.CTkEntry(
        form,
        height=43,
        placeholder_text="Enter class name"
    )
    name_entry.pack(
        fill="x",
        padx=25,
        pady=(6, 16)
    )

    create_label(
        form,
        "DESCRIPTION",
        11,
        True
    ).pack(anchor="w", padx=25)

    description_entry = ctk.CTkTextbox(
        form,
        height=95,
        corner_radius=9
    )
    description_entry.pack(
        fill="x",
        padx=25,
        pady=(6, 18)
    )

    def save_class():
        name = name_entry.get().strip()
        description = description_entry.get("1.0", "end").strip()

        if not name:
            messagebox.showwarning(
                "Missing Information",
                "Please enter a class name."
            )
            return

        if not API_HEADERS.get("Authorization"):
            messagebox.showerror(
                "Authentication Error",
                "You are not logged in. Please log in again."
            )
            return

        try:
            new_class = {
                "name": name,
                "description": description
            }

            result = api_post(
                "/classes/",
                new_class
            )

            messagebox.showinfo(
                "Success",
                f"Class '{name}' created successfully!"
            )

            window.destroy()
            build_dashboard()

        except requests.exceptions.HTTPError as e:
            response = e.response

            if response is not None:
                try:
                    error_message = response.json().get(
                        "detail",
                        response.text
                    )
                except ValueError:
                    error_message = response.text

                messagebox.showerror(
                    "Create Class Failed",
                    f"Server error ({response.status_code}):\n{error_message}"
                )
            else:
                messagebox.showerror(
                    "Create Class Failed",
                    str(e)
                )

        except requests.exceptions.RequestException as e:
            messagebox.showerror(
                "Connection Error",
                f"Cannot connect to Backend:\n{e}"
            )

        except Exception as e:
            messagebox.showerror(
                "Error",
                str(e)
            )

    create_button(
        form,
        "CREATE CLASS",
        save_class,
        BLUE,
        180
    ).pack(
        pady=(0, 20)
    )

# ==================================================
# 9. JOIN CLASS
# ==================================================


def open_join_class():
    window = ctk.CTkToplevel(content_frame)
    window.title("Join Class")
    window.geometry("420x280")
    window.resizable(False, False)
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=18
    )
    form.pack(
        fill="both",
        expand=True,
        padx=22,
        pady=22
    )

    create_label(
        form,
        "Join a Class",
        23,
        True,
        NAVY
    ).pack(pady=(22, 8))

    create_label(
        form,
        "Enter the class code shared by your teacher.",
        12,
        False,
        MUTED
    ).pack(pady=(0, 18))

    code_entry = ctk.CTkEntry(
        form,
        height=43,
        width=280,
        placeholder_text="Example: EV12345"
    )
    code_entry.pack(pady=5)

    def join_class():
        code = code_entry.get().strip().upper()

        if not code:
            messagebox.showwarning(
                "Missing Code",
                "Please enter a class code."
            )
            return

        if not API_HEADERS.get("Authorization"):
            messagebox.showerror(
                "Authentication Error",
                "Please log in again."
            )
            return

        try:
            response = requests.post(
                f"{API_BASE_URL}/classes/join",
                json={
                    "code": code
                },
                headers=API_HEADERS,
                timeout=15
            )

            if response.status_code in (200, 201):
                result = response.json()

                messagebox.showinfo(
                    "Success",
                    "You have successfully joined the class!"
                )

                window.destroy()
                build_dashboard()
                return

            try:
                error_data = response.json()
                error_message = error_data.get(
                    "detail",
                    "Unable to join this class."
                )
            except ValueError:
                error_message = "Unable to join this class."

            messagebox.showerror(
                "Join Class Failed",
                str(error_message)
            )

        except requests.exceptions.ConnectionError:
            messagebox.showerror(
                "Connection Error",
                "Cannot connect to the server. Please check Backend."
            )

        except requests.exceptions.Timeout:
            messagebox.showerror(
                "Timeout",
                "The server took too long to respond."
            )

        except requests.exceptions.RequestException as e:
            messagebox.showerror(
                "Error",
                f"An error occurred: {e}"
            )

    create_button(
        form,
        "JOIN CLASS",
        join_class,
        BLUE,
        180
    ).pack(pady=18)

# ==================================================
# 10. CLASS DETAIL
# ==================================================

def open_class_detail(class_item):
    global current_class
    global class_detail_frame

    current_class = class_item

    clear_frame(main_frame)

    class_detail_frame = ctk.CTkFrame(
        main_frame,
        fg_color=BACKGROUND,
        corner_radius=0
    )
    class_detail_frame.pack(
        fill="both",
        expand=True
    )

    header = ctk.CTkFrame(
        class_detail_frame,
        fg_color=WHITE,
        corner_radius=14
    )
    header.pack(
        fill="x",
        padx=20,
        pady=(20, 10)
    )

    header_content = ctk.CTkFrame(
        header,
        fg_color="transparent"
    )
    header_content.pack(
        fill="x",
        padx=20,
        pady=16
    )

    create_button(
        header_content,
        "← Back",
        build_dashboard,
        NAVY_LIGHT,
        90
    ).pack(side="left", padx=(0, 15))

    title_box = ctk.CTkFrame(
        header_content,
        fg_color="transparent"
    )
    title_box.pack(side="left")

    create_label(
        title_box,
        current_class.get("name", ""),
        22,
        True,
        NAVY
    ).pack(anchor="w")

    create_label(
        title_box,
        "Class code: " + current_class.get("code", ""),
        11,
        False,
        BLUE
    ).pack(anchor="w", pady=(4, 0))

    tabs = ctk.CTkFrame(
        class_detail_frame,
        fg_color=WHITE,
        corner_radius=12
    )
    tabs.pack(
        fill="x",
        padx=20,
        pady=5
    )

    tab_names = [
        "Overview",
        "Vocabulary",
        "Assignments",
        "Members",
        "Leaderboard",
        "Announcements"
    ]

    for tab in tab_names:
        create_button(
            tabs,
            tab,
            lambda selected=tab: show_class_tab(selected),
            NAVY_LIGHT if tab != current_tab else BLUE,
            125
        ).pack(side="left", padx=4, pady=10)

    tab_content = ctk.CTkFrame(
        class_detail_frame,
        fg_color="transparent"
    )
    tab_content.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=10
    )

    show_class_tab(current_tab, tab_content)


# ==================================================
# 11. CLASS TABS
# ==================================================

def show_class_tab(tab_name, parent=None):
    global current_tab

    current_tab = tab_name

    if parent is None:
        if class_detail_frame is None:
            return

        for widget in class_detail_frame.winfo_children():
            if isinstance(widget, ctk.CTkFrame) and widget != class_detail_frame.winfo_children()[0] and widget != class_detail_frame.winfo_children()[1]:
                widget.destroy()

        parent = ctk.CTkFrame(
            class_detail_frame,
            fg_color="transparent"
        )
        parent.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=10
        )

    clear_frame(parent)

    if tab_name == "Overview":
        show_overview_tab(parent)

    elif tab_name == "Vocabulary":
        show_vocabulary_tab(parent)

    elif tab_name == "Assignments":
        show_assignments_tab(parent)

    elif tab_name == "Members":
        show_members_tab(parent)

    elif tab_name == "Leaderboard":
        show_leaderboard_tab(parent)

    elif tab_name == "Announcements":
        show_announcements_tab(parent)


# ==================================================
# 12. OVERVIEW
# ==================================================

def show_overview_tab(parent):
    item = current_class

    create_label(
        parent,
        "Class Overview",
        21,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 15))

    try:
        members = get_class_members(item.get("id"))
        member_count = len(members)
    except requests.exceptions.RequestException as error:
        print("Overview members error:", error)
        member_count = "N/A"

    cards = [
        ("Members", member_count),
        ("Vocabulary", len(item.get("vocabulary", []))),
        ("Assignments", len(item.get("assignments", [])))
    ]

    row = ctk.CTkFrame(
        parent,
        fg_color="transparent"
    )
    row.pack(fill="x")

    for title, value in cards:
        card = ctk.CTkFrame(
            row,
            fg_color=WHITE,
            corner_radius=13
        )
        card.pack(
            side="left",
            fill="both",
            expand=True,
            padx=6,
            pady=5
        )

        create_label(
            card,
            title,
            13,
            False,
            MUTED
        ).pack(pady=(18, 5))

        create_label(
            card,
            str(value),
            27,
            True,
            BLUE
        ).pack(pady=(0, 18))

    description = ctk.CTkFrame(
        parent,
        fg_color=WHITE,
        corner_radius=13
    )
    description.pack(
        fill="x",
        pady=15
    )

    create_label(
        description,
        "About this class",
        16,
        True,
        NAVY
    ).pack(
        anchor="w",
        padx=18,
        pady=(15, 5)
    )

    create_label(
        description,
        item.get("description") or "No description available.",
        13,
        False,
        MUTED
    ).pack(
        anchor="w",
        padx=18,
        pady=(0, 18)
    )

# ==================================================
# 13. VOCABULARY TAB
# ==================================================


def show_vocabulary_tab(parent):
    global current_class

    create_label(
        parent,
        "Class Vocabulary",
        21,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 12))

    create_label(
        parent,
        "Manage and explore vocabulary shared with your class.",
        12,
        False,
        MUTED
    ).pack(anchor="w", pady=(0, 15))

    action_frame = ctk.CTkFrame(
        parent,
        fg_color="transparent"
    )
    action_frame.pack(fill="x", pady=(0, 15))

    create_button(
        action_frame,
        "+ Add Existing Words",
        lambda: open_add_existing_words(parent),
        BLUE,
        180
    ).pack(side="left", padx=(0, 10))

    create_button(
        action_frame,
        "+ Create New Word",
        lambda: open_add_custom_word(parent),
        NAVY_LIGHT,
        180
    ).pack(side="left")

    class_id = current_class.get("id")

    if not class_id:
        create_label(
            parent,
            "Cannot identify this class.",
            13,
            False,
            RED
        ).pack(pady=20)
        return

    try:
        vocabulary_sets = api_get(
            f"/classes/{class_id}/vocabulary-sets"
        )

        topics = api_get("/topics/")

        topic_map = {
            topic.get("id"): topic.get("name", "Unknown Topic")
            for topic in topics
        }

    except requests.exceptions.RequestException as e:
        messagebox.showerror(
            "Loading Error",
            f"Cannot load vocabulary:\n{e}"
        )
        return

    create_label(
        parent,
        "Shared Vocabulary Sets",
        17,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 10))

    if not vocabulary_sets:
        create_label(
            parent,
            "No vocabulary sets have been added yet.",
            13,
            False,
            MUTED
        ).pack(pady=20)

    for collection in vocabulary_sets:
        topic_id = collection.get("topic_id")
        topic_name = topic_map.get(
            topic_id,
            f"Topic {topic_id}"
        )

        card = ctk.CTkFrame(
            parent,
            fg_color=WHITE,
            corner_radius=12
        )
        card.pack(fill="x", pady=6)

        create_label(
            card,
            topic_name,
            17,
            True,
            NAVY
        ).pack(
            anchor="w",
            padx=18,
            pady=(14, 5)
        )

        try:
            words = api_get(
                f"/vocabulary/?topic_id={topic_id}&skip=0&limit=1000"
            )
            word_count = len(words)

        except requests.exceptions.RequestException:
            word_count = 0

        create_label(
            card,
            f"{word_count} words available",
            12,
            False,
            MUTED
        ).pack(
            anchor="w",
            padx=18,
            pady=(0, 10)
        )

        create_button(
            card,
            "VIEW WORDS",
            lambda tid=topic_id, name=topic_name:
                view_topic_words(tid, name),
            BLUE,
            130
        ).pack(
            anchor="w",
            padx=18,
            pady=(0, 14)
        )

    # Custom vocabulary
    try:
        custom_words = api_get(
            f"/classes/{class_id}/custom-vocabulary"
        )
    except requests.exceptions.RequestException:
        custom_words = []

    create_label(
        parent,
        "Custom Class Vocabulary",
        17,
        True,
        NAVY
    ).pack(anchor="w", pady=(25, 10))

    if not custom_words:
        create_label(
            parent,
            "No custom words have been added.",
            13,
            False,
            MUTED
        ).pack(pady=15)

    for item in custom_words:
        card = ctk.CTkFrame(
            parent,
            fg_color=WHITE,
            corner_radius=12
        )
        card.pack(fill="x", pady=5)

        create_label(
            card,
            item.get("word", ""),
            17,
            True,
            NAVY
        ).pack(
            anchor="w",
            padx=18,
            pady=(12, 3)
        )

        create_label(
            card,
            f"{item.get('phonetic') or ''}  |  "
            f"{item.get('part_of_speech') or ''}",
            11,
            False,
            MUTED
        ).pack(
            anchor="w",
            padx=18
        )

        create_label(
            card,
            item.get("meaning", ""),
            13,
            False,
            TEXT
        ).pack(
            anchor="w",
            padx=18,
            pady=(3, 12)
        )


def view_topic_words(topic_id, topic_name):
    window = ctk.CTkToplevel(content_frame)
    window.title(f"{topic_name} Vocabulary")
    window.geometry("750x650")
    window.configure(fg_color=BACKGROUND)

    window.grab_set()

    header = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=12
    )
    header.pack(
        fill="x",
        padx=20,
        pady=20
    )

    create_label(
        header,
        topic_name,
        23,
        True,
        NAVY
    ).pack(
        anchor="w",
        padx=20,
        pady=(15, 5)
    )

    try:
        words = api_get(
            f"/vocabulary/?topic_id={topic_id}&skip=0&limit=1000"
        )
    except requests.exceptions.RequestException as e:
        messagebox.showerror(
            "Error",
            f"Cannot load words:\n{e}"
        )
        window.destroy()
        return

    create_label(
        header,
        f"{len(words)} vocabulary words",
        12,
        False,
        MUTED
    ).pack(
        anchor="w",
        padx=20,
        pady=(0, 15)
    )

    search_entry = ctk.CTkEntry(
        window,
        placeholder_text="Search vocabulary...",
        height=40
    )
    search_entry.pack(
        fill="x",
        padx=20,
        pady=(0, 12)
    )

    word_frame = ctk.CTkScrollableFrame(
        window,
        fg_color="transparent"
    )
    word_frame.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=(0, 20)
    )

    def display_words(search_text=""):
        clear_frame(word_frame)

        filtered = [
            word for word in words
            if search_text.lower() in (
                word.get("word", "") + " " +
                word.get("meaning", "")
            ).lower()
        ]

        if not filtered:
            create_label(
                word_frame,
                "No matching vocabulary found.",
                13,
                False,
                MUTED
            ).pack(pady=20)
            return

        for word in filtered:
            card = ctk.CTkFrame(
                word_frame,
                fg_color=WHITE,
                corner_radius=10
            )
            card.pack(fill="x", pady=5)

            create_label(
                card,
                word.get("word", ""),
                18,
                True,
                NAVY
            ).pack(
                anchor="w",
                padx=15,
                pady=(12, 2)
            )

            create_label(
                card,
                f"{word.get('phonetic') or ''}   "
                f"•   {word.get('part_of_speech') or ''}",
                11,
                False,
                MUTED
            ).pack(
                anchor="w",
                padx=15,
                pady=2
            )

            create_label(
                card,
                word.get("meaning", ""),
                13,
                True,
                TEXT
            ).pack(
                anchor="w",
                padx=15,
                pady=3
            )

            create_label(
                card,
                "Example: " + (word.get("example") or "No example"),
                12,
                False,
                MUTED
            ).pack(
                anchor="w",
                padx=15,
                pady=(3, 2)
            )

            create_label(
                card,
                word.get("example_meaning") or "",
                11,
                False,
                MUTED
            ).pack(
                anchor="w",
                padx=15,
                pady=(0, 12)
            )

    search_entry.bind(
        "<KeyRelease>",
        lambda event: display_words(search_entry.get())
    )

    display_words()


def open_add_existing_words(parent):
    class_id = current_class.get("id")

    try:
        words = api_get(
            "/vocabulary/?skip=0&limit=1000"
        )
    except requests.exceptions.RequestException as e:
        messagebox.showerror(
            "Error",
            f"Cannot load your vocabulary:\n{e}"
        )
        return

    if not words:
        messagebox.showinfo(
            "Vocabulary",
            "Your vocabulary collection is empty."
        )
        return

    window = ctk.CTkToplevel(content_frame)
    window.title("Add Existing Words")
    window.geometry("500x350")
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=15
    )
    form.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=20
    )

    create_label(
        form,
        "Add Existing Word",
        22,
        True,
        NAVY
    ).pack(
        anchor="w",
        padx=20,
        pady=(20, 8)
    )

    create_label(
        form,
        "Select a word from your vocabulary collection.",
        12,
        False,
        MUTED
    ).pack(
        anchor="w",
        padx=20,
        pady=(0, 15)
    )

    word_map = {
        f"{item.get('word', '')} — {item.get('meaning', '')}":
        item
        for item in words
    }

    word_select = ctk.CTkOptionMenu(
        form,
        values=list(word_map.keys()),
        height=42
    )
    word_select.pack(
        fill="x",
        padx=20,
        pady=10
    )

    def add_selected_word():
        selected = word_map.get(word_select.get())

        if not selected:
            return

        payload = {
            "word": selected.get("word", ""),
            "meaning": selected.get("meaning", ""),
            "phonetic": selected.get("phonetic"),
            "part_of_speech": selected.get("part_of_speech"),
            "example": selected.get("example"),
            "example_meaning": selected.get("example_meaning")
        }

        try:
            api_post(
                f"/classes/{class_id}/custom-vocabulary",
                payload
            )

            messagebox.showinfo(
                "Success",
                f"'{payload['word']}' has been added to your class."
            )

            window.destroy()
            clear_frame(parent)
            show_vocabulary_tab(parent)

        except requests.exceptions.HTTPError as e:
            response = e.response
            detail = response.text if response is not None else str(e)

            messagebox.showerror(
                "Add Word Failed",
                detail
            )

        except requests.exceptions.RequestException as e:
            messagebox.showerror(
                "Connection Error",
                str(e)
            )

    create_button(
        form,
        "ADD TO CLASS",
        add_selected_word,
        BLUE,
        180
    ).pack(pady=20)


def open_add_custom_word(parent):
    class_id = current_class.get("id")

    window = ctk.CTkToplevel(content_frame)
    window.title("Create New Vocabulary")
    window.geometry("520x680")
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkScrollableFrame(
        window,
        fg_color=WHITE,
        corner_radius=15
    )
    form.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=20
    )

    create_label(
        form,
        "Create New Word",
        23,
        True,
        NAVY
    ).pack(
        anchor="w",
        padx=20,
        pady=(20, 15)
    )

    def add_field(title, placeholder):
        create_label(
            form,
            title,
            12,
            True,
            NAVY
        ).pack(
            anchor="w",
            padx=20,
            pady=(8, 3)
        )

        entry = ctk.CTkEntry(
            form,
            height=40,
            placeholder_text=placeholder
        )
        entry.pack(
            fill="x",
            padx=20,
            pady=(0, 5)
        )
        return entry

    word_entry = add_field("WORD *", "Enter English word")
    meaning_entry = add_field("MEANING *", "Enter Vietnamese meaning")
    phonetic_entry = add_field("PHONETIC", "/ pronunciation /")
    pos_entry = add_field("PART OF SPEECH", "noun, verb, adjective...")

    create_label(
        form,
        "EXAMPLE",
        12,
        True,
        NAVY
    ).pack(anchor="w", padx=20, pady=(8, 3))

    example_entry = ctk.CTkTextbox(
        form,
        height=65
    )
    example_entry.pack(
        fill="x",
        padx=20,
        pady=(0, 5)
    )

    create_label(
        form,
        "EXAMPLE MEANING",
        12,
        True,
        NAVY
    ).pack(anchor="w", padx=20, pady=(8, 3))

    example_meaning_entry = ctk.CTkTextbox(
        form,
        height=65
    )
    example_meaning_entry.pack(
        fill="x",
        padx=20,
        pady=(0, 12)
    )

    def save_word():
        word = word_entry.get().strip()
        meaning = meaning_entry.get().strip()

        if not word or not meaning:
            messagebox.showwarning(
                "Missing Information",
                "Word and Meaning are required."
            )
            return

        payload = {
            "word": word,
            "meaning": meaning,
            "phonetic": phonetic_entry.get().strip() or None,
            "part_of_speech": pos_entry.get().strip() or None,
            "example": example_entry.get("1.0", "end").strip() or None,
            "example_meaning": example_meaning_entry.get("1.0", "end").strip() or None
        }

        try:
            api_post(
                f"/classes/{class_id}/custom-vocabulary",
                payload
            )

            messagebox.showinfo(
                "Success",
                f"'{word}' has been added to your class."
            )

            window.destroy()
            clear_frame(parent)
            show_vocabulary_tab(parent)

        except requests.exceptions.HTTPError as e:
            response = e.response
            detail = response.text if response is not None else str(e)

            messagebox.showerror(
                "Create Word Failed",
                detail
            )

        except requests.exceptions.RequestException as e:
            messagebox.showerror(
                "Connection Error",
                str(e)
            )

    create_button(
        form,
        "SAVE WORD",
        save_word,
        BLUE,
        180
    ).pack(pady=15)

def add_vocabulary_set(parent):
    class_id = current_class.get("id")

    if not class_id:
        messagebox.showerror(
            "Error",
            "Cannot identify the current class."
        )
        return

    if not API_HEADERS.get("Authorization"):
        messagebox.showerror(
            "Authentication Error",
            "Please log in again."
        )
        return

    # Load topics from Backend
    try:
        topics = api_get("/topics/")

        if not topics:
            messagebox.showinfo(
                "Vocabulary",
                "There are no topics available."
            )
            return

    except requests.exceptions.RequestException as e:
        messagebox.showerror(
            "Connection Error",
            f"Cannot load topics:\n{e}"
        )
        return

    # Create selection window
    window = ctk.CTkToplevel(content_frame)
    window.title("Add Vocabulary Set")
    window.geometry("440x300")
    window.resizable(False, False)
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=18
    )
    form.pack(
        fill="both",
        expand=True,
        padx=22,
        pady=22
    )

    create_label(
        form,
        "Add Vocabulary Set",
        22,
        True,
        NAVY
    ).pack(
        anchor="w",
        padx=22,
        pady=(22, 8)
    )

    create_label(
        form,
        "Choose a topic to share with your class.",
        12,
        False,
        MUTED
    ).pack(
        anchor="w",
        padx=22,
        pady=(0, 18)
    )

    # Map topic name to topic ID
    topic_map = {
        topic.get("name", "Topic"): topic.get("id")
        for topic in topics
        if topic.get("id") is not None
    }

    topic_names = list(topic_map.keys())

    if not topic_names:
        window.destroy()
        messagebox.showinfo(
            "Vocabulary",
            "No valid topics were found."
        )
        return

    topic_select = ctk.CTkOptionMenu(
        form,
        values=topic_names,
        height=42,
        fg_color=NAVY_LIGHT,
        button_color=BLUE,
        button_hover_color=BLUE_HOVER
    )
    topic_select.pack(
        fill="x",
        padx=22,
        pady=(0, 22)
    )

    def save_vocabulary_set():
        selected_name = topic_select.get()
        topic_id = topic_map.get(selected_name)

        if topic_id is None:
            messagebox.showwarning(
                "Warning",
                "Please select a valid topic."
            )
            return

        try:
            api_post(
                f"/classes/{class_id}/vocabulary-sets",
                {
                    "topic_id": topic_id
                }
            )

            # Update the current screen
            current_class.setdefault(
                "vocabulary", []
            ).append({
                "name": selected_name,
                "topic_id": topic_id,
                "words": []
            })

            messagebox.showinfo(
                "Success",
                f"'{selected_name}' has been added to this class."
            )

            window.destroy()

            clear_frame(parent)
            show_vocabulary_tab(parent)

        except requests.exceptions.HTTPError as e:
            response = e.response

            if response is not None:
                try:
                    error_message = response.json().get(
                        "detail",
                        response.text
                    )
                except ValueError:
                    error_message = response.text

                messagebox.showerror(
                    "Add Vocabulary Failed",
                    f"Server error ({response.status_code}):\n{error_message}"
                )
            else:
                messagebox.showerror(
                    "Add Vocabulary Failed",
                    str(e)
                )

        except requests.exceptions.RequestException as e:
            messagebox.showerror(
                "Connection Error",
                str(e)
            )

        except Exception as e:
            messagebox.showerror(
                "Error",
                str(e)
            )

    create_button(
        form,
        "ADD TO CLASS",
        save_vocabulary_set,
        BLUE,
        180
    ).pack(pady=(0, 20))


# ==================================================
# 14. ASSIGNMENTS TAB
# ==================================================

def show_assignments_tab(parent):
    create_label(
        parent,
        "Assignments",
        21,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 12))

    create_button(
        parent,
        "+ Create Assignment",
        create_assignment,
        BLUE,
        180
    ).pack(anchor="w", pady=(0, 12))

    assignments = current_class.get("assignments", [])

    if not assignments:
        create_label(
            parent,
            "No assignments yet.",
            14,
            False,
            MUTED
        ).pack(pady=30)
        return

    for assignment in assignments:
        card = ctk.CTkFrame(
            parent,
            fg_color=WHITE,
            corner_radius=12
        )
        card.pack(fill="x", pady=6)

        create_label(
            card,
            assignment.get("title", "Assignment"),
            16,
            True,
            NAVY
        ).pack(
            anchor="w",
            padx=15,
            pady=(12, 4)
        )

        create_label(
            card,
            assignment.get("description", ""),
            12,
            False,
            MUTED
        ).pack(
            anchor="w",
            padx=15,
            pady=(0, 12)
        )


def create_assignment():
    window = ctk.CTkToplevel(content_frame)
    window.title("Create Assignment")
    window.geometry("440x420")
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=15
    )
    form.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=20
    )

    create_label(
        form,
        "New Assignment",
        21,
        True,
        NAVY
    ).pack(pady=(20, 15))

    title_entry = ctk.CTkEntry(
        form,
        height=42,
        placeholder_text="Assignment title"
    )
    title_entry.pack(
        fill="x",
        padx=22,
        pady=8
    )

    description_entry = ctk.CTkTextbox(
        form,
        height=110
    )
    description_entry.pack(
        fill="x",
        padx=22,
        pady=8
    )

    def save_assignment():
        title = title_entry.get().strip()
        description = description_entry.get("1.0", "end").strip()

        if not title:
            messagebox.showwarning(
                "Missing Title",
                "Please enter an assignment title."
            )
            return

        current_class.setdefault("assignments", []).append({
            "title": title,
            "description": description,
            "completed": []
        })

        save_classes_data()
        window.destroy()
        open_class_detail(current_class)

    create_button(
        form,
        "SAVE ASSIGNMENT",
        save_assignment,
        BLUE,
        190
    ).pack(pady=15)


# ==================================================
# 15. MEMBERS TAB
# ==================================================

def show_members_tab(parent):
    create_label(
        parent,
        "Class Members",
        21,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 5))

    create_label(
        parent,
        "People who are learning in this classroom.",
        12,
        False,
        MUTED
    ).pack(anchor="w", pady=(0, 15))

    try:
        members = get_class_members(current_class.get("id"))

    except requests.exceptions.RequestException as error:
        messagebox.showerror(
            "Members Error",
            f"Could not load class members:\n{error}"
        )

        create_label(
            parent,
            "Unable to load members. Please try again.",
            13,
            False,
            RED
        ).pack(pady=20)

        create_button(
            parent,
            "Refresh Members",
            lambda: show_class_tab("Members"),
            BLUE,
            160
        ).pack(pady=10)

        return

    # Member count
    summary = ctk.CTkFrame(
        parent,
        fg_color=WHITE,
        corner_radius=12
    )
    summary.pack(
        fill="x",
        pady=(0, 12)
    )

    create_label(
        summary,
        f"Total members: {len(members)}",
        15,
        True,
        BLUE
    ).pack(
        anchor="w",
        padx=18,
        pady=14
    )

    if not members:
        create_label(
            parent,
            "No members found in this class.",
            13,
            False,
            MUTED
        ).pack(pady=25)
        return

    for member in members:
        card = ctk.CTkFrame(
            parent,
            fg_color=WHITE,
            corner_radius=12,
            border_width=1,
            border_color="#E2E8F0"
        )
        card.pack(
            fill="x",
            pady=5
        )

        # Avatar using the first letter of the name
        name = member.get("full_name") or "Unknown User"
        email = member.get("email") or "No email"
        role = (member.get("role") or "student").lower()

        avatar = ctk.CTkFrame(
            card,
            width=42,
            height=42,
            corner_radius=21,
            fg_color="#DBEAFE"
        )
        avatar.pack(
            side="left",
            padx=15,
            pady=12
        )
        avatar.pack_propagate(False)

        create_label(
            avatar,
            name[0].upper(),
            17,
            True,
            BLUE
        ).place(
            relx=0.5,
            rely=0.5,
            anchor="center"
        )

        # Name and email
        info = ctk.CTkFrame(
            card,
            fg_color="transparent"
        )
        info.pack(
            side="left",
            fill="both",
            expand=True,
            pady=10
        )

        create_label(
            info,
            name,
            14,
            True,
            NAVY
        ).pack(anchor="w")

        create_label(
            info,
            email,
            11,
            False,
            MUTED
        ).pack(anchor="w", pady=(3, 0))

        # Role
        if role == "teacher":
            role_text = "TEACHER"
            role_color = BLUE
        else:
            role_text = "STUDENT"
            role_color = GREEN

        create_label(
            card,
            role_text,
            11,
            True,
            role_color
        ).pack(
            side="right",
            padx=18,
            pady=15
        )

# ==================================================
# 16. LEADERBOARD
# ==================================================
def show_leaderboard_tab(parent):
    create_label(
        parent,
        "Leaderboard",
        21,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 15))

    create_label(
        parent,
        "Class member ranking",
        12,
        False,
        MUTED
    ).pack(anchor="w", pady=(0, 12))

    try:
        members = get_class_members(current_class.get("id"))
    except requests.exceptions.RequestException as error:
        messagebox.showerror(
            "Leaderboard Error",
            str(error)
        )
        return

    if not members:
        create_label(
            parent,
            "No members available.",
            13,
            False,
            MUTED
        ).pack(pady=20)
        return

    for index, member in enumerate(members, start=1):
        card = ctk.CTkFrame(
            parent,
            fg_color=WHITE,
            corner_radius=10
        )
        card.pack(
            fill="x",
            pady=5
        )

        name = member.get("full_name") or "Unknown User"
        email = member.get("email") or "No email"

        create_label(
            card,
            f"#{index}",
            16,
            True,
            BLUE
        ).pack(side="left", padx=18, pady=13)

        info = ctk.CTkFrame(
            card,
            fg_color="transparent"
        )
        info.pack(side="left", pady=8)

        create_label(
            info,
            name,
            13,
            True,
            NAVY
        ).pack(anchor="w")

        create_label(
            info,
            email,
            11,
            False,
            MUTED
        ).pack(anchor="w")
# ==================================================
# 17. ANNOUNCEMENTS
# ==================================================

def show_announcements_tab(parent):
    create_label(
        parent,
        "Class Announcements",
        21,
        True,
        NAVY
    ).pack(anchor="w", pady=(5, 12))

    create_button(
        parent,
        "+ New Announcement",
        create_announcement,
        BLUE,
        190
    ).pack(anchor="w", pady=(0, 12))

    announcements = current_class.get("announcements", [])

    if not announcements:
        create_label(
            parent,
            "No announcements yet.",
            14,
            False,
            MUTED
        ).pack(pady=30)
        return

    for announcement in announcements:
        card = ctk.CTkFrame(
            parent,
            fg_color=WHITE,
            corner_radius=12
        )
        card.pack(fill="x", pady=6)

        create_label(
            card,
            announcement.get("title", ""),
            16,
            True,
            NAVY
        ).pack(
            anchor="w",
            padx=15,
            pady=(12, 4)
        )

        create_label(
            card,
            announcement.get("content", ""),
            12,
            False,
            MUTED
        ).pack(
            anchor="w",
            padx=15,
            pady=(0, 12)
        )


def create_announcement():
    window = ctk.CTkToplevel(content_frame)
    window.title("New Announcement")
    window.geometry("440x400")
    window.configure(fg_color=BACKGROUND)
    window.grab_set()

    form = ctk.CTkFrame(
        window,
        fg_color=WHITE,
        corner_radius=15
    )
    form.pack(
        fill="both",
        expand=True,
        padx=20,
        pady=20
    )

    create_label(
        form,
        "New Announcement",
        21,
        True,
        NAVY
    ).pack(pady=(20, 15))

    title_entry = ctk.CTkEntry(
        form,
        height=42,
        placeholder_text="Announcement title"
    )
    title_entry.pack(
        fill="x",
        padx=22,
        pady=8
    )

    content_entry = ctk.CTkTextbox(
        form,
        height=110
    )
    content_entry.pack(
        fill="x",
        padx=22,
        pady=8
    )

    def save_announcement():
        title = title_entry.get().strip()
        content = content_entry.get("1.0", "end").strip()

        if not title or not content:
            messagebox.showwarning(
                "Missing Information",
                "Please enter a title and content."
            )
            return

        current_class.setdefault("announcements", []).append({
            "title": title,
            "content": content
        })

        save_classes_data()
        window.destroy()
        open_class_detail(current_class)

    create_button(
        form,
        "PUBLISH",
        save_announcement,
        BLUE,
        160
    ).pack(pady=15)
