"""
Etsy Seller Account Registration Script (CDP Bridge Edition)
=============================================================
Automates seller account creation at https://www.etsy.com/join
using the devtools-inspector CDP bridge (localhost:3005) to drive a real
Chrome instance, bypassing Etsy's anti-bot protections.

Prerequisites:
    1. Launch Chrome: cd devtools-inspector && npm run launch-chrome -- --url https://www.etsy.com/join
    2. Start bridge:  cd devtools-inspector && npm start
    3. Then run:      python pro_account_register/register_etsy.py

Usage:
    python pro_account_register/register_etsy.py
    python pro_account_register/register_etsy.py --profile pro_account_register/etsy_seller_profile.txt
    python pro_account_register/register_etsy.py --bridge http://localhost:3005
    python pro_account_register/register_etsy.py --line 39 --phone 6692506085
"""
import sys
import os
import time
import re
import json
import argparse
import urllib.request
import urllib.error

os.environ["NO_PROXY"] = "localhost,127.0.0.1," + os.environ.get("NO_PROXY", "")
os.environ["no_proxy"] = "localhost,127.0.0.1," + os.environ.get("no_proxy", "")

_log_fn = None

def print(*args, **kwargs):
    global _log_fn
    kwargs.setdefault('flush', True)
    if _log_fn is not None:
        try:
            msg = " ".join(str(arg) for arg in args)
            _log_fn(msg)
            return
        except Exception:
            pass
    import builtins
    builtins.print(*args, **kwargs)


BRIDGE_URL = "http://localhost:3005"


def bridge_get(path):
    """GET request to the CDP bridge API."""
    url = f"{BRIDGE_URL}{path}"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        print(f"  [!] Bridge GET {path} failed: {e.code} - {err_body}")
        return None
    except Exception as e:
        print(f"  [!] Bridge GET {path} failed: {e}")
        return None


def bridge_eval(expression):
    """Execute JavaScript in the page via the CDP bridge."""
    url = f"{BRIDGE_URL}/eval"
    data = json.dumps({"expression": expression}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            return result.get("result")
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        print(f"  [!] Bridge eval failed: {e.code} - {err_body}")
        return None
    except Exception as e:
        print(f"  [!] Bridge eval failed: {e}")
        return None


def bridge_navigate_cdp(url):
    """Navigate the current tab to a URL via CDP Page.navigate."""
    data = json.dumps({"url": url}).encode("utf-8")
    try:
        req = urllib.request.Request(f"{BRIDGE_URL}/navigate", data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"  [!] Bridge navigate failed: {e}")
        return None


def bridge_open_new_tab(url):
    """Open a URL in a brand-new Chrome tab and re-attach the bridge to it."""
    data = json.dumps({"url": url}).encode("utf-8")
    try:
        req = urllib.request.Request(f"{BRIDGE_URL}/new-tab", data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"  [!] Bridge new-tab failed: {e}")
        return None


def bridge_reset_browser():
    """Full reset: clear cookies+cache, close all tabs, open a fresh blank tab."""
    try:
        req = urllib.request.Request(f"{BRIDGE_URL}/reset-browser", data=b"{}", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"  [!] Bridge reset-browser failed: {e}")
        return None


def get_page_info():
    """Get current page URL and title."""
    info = bridge_get("/page")
    if info:
        return info.get("url", ""), info.get("title", "")
    return "", ""


def fill_input_js(selector, value):
    """Fill an input field using React-compatible JS."""
    escaped_val = value.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
    result = bridge_eval(f"""
    (() => {{
        const el = document.querySelector('{selector}');
        if (!el) return 'NOT_FOUND';
        el.focus();
        try {{
            const setter = Object.getOwnPropertyDescriptor(
                window.HTMLInputElement.prototype, "value"
            ).set;
            setter.call(el, '{escaped_val}');
        }} catch (e) {{
            el.value = '{escaped_val}';
        }}
        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
        el.dispatchEvent(new Event('blur', {{ bubbles: true }}));
        return 'FILLED';
    }})()
    """)
    return result == "FILLED"


def fill_input_typed(selector, value):
    """Fill by simulating focus, clear, then character-by-character input events."""
    escaped_val = value.replace("\\", "\\\\").replace("'", "\\'")
    result = bridge_eval(f"""
    (() => {{
        const el = document.querySelector('{selector}');
        if (!el) return 'NOT_FOUND';
        el.focus();
        el.value = '';
        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        const val = '{escaped_val}';
        for (let i = 0; i < val.length; i++) {{
            el.value += val[i];
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        }}
        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
        el.dispatchEvent(new Event('blur', {{ bubbles: true }}));
        return 'TYPED';
    }})()
    """)
    return result == "TYPED"


def fill_field(selector, value):
    """Safely fill an input using React-compatible setter, falling back to typed simulation."""
    if fill_input_js(selector, value):
        return True
    return fill_input_typed(selector, value)


def click_element(selector):
    """Click an element by CSS selector."""
    result = bridge_eval(f"""
    (() => {{
        const el = document.querySelector('{selector}');
        if (!el) return 'NOT_FOUND';
        el.click();
        return 'CLICKED';
    }})()
    """)
    return result == "CLICKED"


def click_element_cdp(selector):
    """Click an element using real mouse coordinates via the CDP bridge's /click endpoint."""
    url = f"{BRIDGE_URL}/click"
    data = json.dumps({"selector": selector}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                return True
            else:
                print(f"  [!] CDP click failed for '{selector}': {result.get('error')}")
                return False
    except Exception as e:
        print(f"  [!] CDP click call failed for '{selector}': {e}")
        return False


def click_coords(x, y):
    """Click at coordinates (x, y) using the CDP bridge's coordinate click endpoint."""
    url = f"{BRIDGE_URL}/click"
    data = json.dumps({"x": x, "y": y}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            return result.get("ok", False)
    except Exception as e:
        print(f"  [!] CDP click_coords call failed: {e}")
        return False


def type_text(text):
    """Type text character-by-character using the CDP bridge's type endpoint."""
    url = f"{BRIDGE_URL}/type"
    data = json.dumps({"text": text}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            return result.get("ok", False)
    except Exception as e:
        print(f"  [!] CDP type_text call failed: {e}")
        return False


def save_screenshot(filepath):
    """Save a screenshot of the active tab using the CDP bridge's /screenshot endpoint."""
    url = f"{BRIDGE_URL}/screenshot"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=15) as resp:
            with open(filepath, "wb") as f:
                f.write(resp.read())
            return True
    except Exception as e:
        print(f"  [!] Failed to capture/save screenshot to {filepath}: {e}")
        return False


def click_by_text(text, tag="button,a", exact=False):
    """Click a visible, enabled element matching text content."""
    escaped = text.replace("'", "\\'")
    js_exact = "true" if exact else "false"
    result = bridge_eval(f"""
    (() => {{
        const els = Array.from(document.querySelectorAll('{tag}'));
        let el = els.find(e => {{
            const rect = e.getBoundingClientRect();
            const style = window.getComputedStyle(e);
            return rect.width > 5 && rect.height > 5 &&
                   rect.left >= 0 &&
                   !e.disabled &&
                   style.display !== 'none' &&
                   style.visibility !== 'hidden' &&
                   style.opacity !== '0' &&
                   style.pointerEvents !== 'none' &&
                   e.textContent.trim().toLowerCase() === '{escaped}'.toLowerCase();
        }});
        if (!el && !{js_exact}) {{
            el = els.find(e => {{
                const rect = e.getBoundingClientRect();
                const style = window.getComputedStyle(e);
                return rect.width > 5 && rect.height > 5 &&
                       rect.left >= 0 &&
                       !e.disabled &&
                       style.display !== 'none' &&
                       style.visibility !== 'hidden' &&
                       style.opacity !== '0' &&
                       style.pointerEvents !== 'none' &&
                       e.textContent.trim().toLowerCase().includes('{escaped}'.toLowerCase());
            }});
        }}
        if (el) {{ el.click(); return 'CLICKED'; }}
        return 'NOT_FOUND';
    }})()
    """)
    return result == "CLICKED"


def dump_visible_inputs():
    """Get all visible form inputs from the page."""
    raw = bridge_eval("""
    JSON.stringify(Array.from(document.querySelectorAll('input, select, textarea, button[type="submit"]'))
        .filter(el => el.offsetWidth > 0 && el.offsetHeight > 0)
        .map(el => ({
            tag: el.tagName.toLowerCase(),
            id: el.id || '',
            name: el.name || '',
            type: el.type || '',
            placeholder: el.placeholder || '',
            ariaLabel: el.getAttribute('aria-label') || '',
            dataTestId: el.getAttribute('data-testid') || '',
            value: (el.value || '').substring(0, 40)
        })))
    """)
    if raw:
        return json.loads(raw)
    return []


def get_body_text():
    """Get visible page text."""
    raw = bridge_eval("document.body.innerText.substring(0, 3000)")
    return raw or ""


def parse_business_profile(filepath):
    """Parse the business profile text file into a dict."""
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Business profile not found at {filepath}")
    data = {}
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            m = re.match(r"^([A-Za-z][A-Za-z /&()]+?):\s*(.+)$", line)
            if m:
                data[m.group(1).strip()] = m.group(2).strip()
    return data


def parse_dataset_line(filepath, line_index=None):
    """Parse a specific line of dataset or pick a random one if line_index is None."""
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Dataset not found at {filepath}")

    with open(filepath, 'r', encoding='utf-8-sig') as f:
        lines = [line.strip() for line in f.readlines() if line.strip()]

    if not lines:
        raise ValueError(f"Dataset file is empty: {filepath}")

    import random
    if line_index is None:
        line_index = random.randint(0, len(lines) - 1)
        print(f"  [Dataset] Randomly selected line index {line_index + 1} (1-based) out of {len(lines)} total lines")
    elif line_index < 0 or line_index >= len(lines):
        raise IndexError(f"Line index {line_index} out of bounds. Total lines: {len(lines)}")

    line = lines[line_index]
    parts = line.split('|')
    if len(parts) < 8:
        raise ValueError(f"Unexpected line format in dataset: {line}")

    dob = parts[6]

    return {
        "first_name": parts[0],
        "last_name": parts[1],
        "address": parts[2],
        "city": parts[3],
        "state": parts[4],
        "zip": parts[5],
        "dob_str": dob,
        "ssn": parts[7].replace("-", "")
    }, line_index


def save_details(filename_specific, filename_unified, profile, email, password, status="Unknown", url="", title="", profile_path=None):
    """Save registration outcome to specific file, update the original business profile, and append to unified file."""
    content_lines = [
        "Etsy Seller Account Registration Details & Business Profile",
        "=" * 60,
        "Business Type: Handmade / Vintage Goods Seller",
        "",
        "--- SHOP DETAILS ---",
        f"Shop Name: {profile.get('Shop Name', profile.get('DBA (Doing Business As)', 'N/A'))}",
        f"Business Type: {profile.get('Business Type', 'Sole Proprietor')}",
        "",
        "--- ACCOUNT REPRESENTATIVE (Owner) ---",
        f"Full Name: {profile.get('Full Name', 'N/A')}",
        f"Date of Birth: {profile.get('Date of Birth', 'N/A')}",
        f"Email: {profile.get('Email', 'N/A')}",
        f"Phone: {profile.get('Phone', '669-250-6085')}",
        f"Personal Address: {profile.get('Personal Address', profile.get('Representative Address', 'N/A'))}",
        "",
        "--- REGISTRATION / CREDENTIAL DETAILS ---",
        f"Etsy Username (Email): {email}",
        f"Etsy Password: {password}",
        f"Registration Status: {status}",
        f"Final URL: {url}",
        f"Final Title: {title}",
        f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 60
    ]
    specific_content = "\n".join(content_lines)
    with open(filename_specific, "w", encoding="utf-8") as f:
        f.write(specific_content)

    if profile_path and os.path.exists(profile_path):
        try:
            with open(profile_path, "r", encoding="utf-8") as f:
                orig = f.read()
            credentials_section = f"""--- ETSY ACCOUNT CREDENTIALS ---
Email: {email}
Password: {password}
Status: {status}
Final URL: {url}
Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}"""
            if "--- ETSY ACCOUNT CREDENTIALS ---" in orig:
                pattern = r"--- ETSY ACCOUNT CREDENTIALS ---.*?(?=\n---|\Z)"
                new_orig = re.sub(pattern, credentials_section, orig, flags=re.DOTALL)
            else:
                new_orig = orig + "\n\n" + credentials_section
            with open(profile_path, "w", encoding="utf-8") as f:
                f.write(new_orig)
        except Exception as e:
            print(f"Warning: failed to update original profile file: {e}")

    file_exists = os.path.exists(filename_unified)
    with open(filename_unified, "a", encoding="utf-8") as f:
        if not file_exists:
            f.write("Unified Etsy Seller Account Registration Results\n")
            f.write("=" * 60 + "\n\n")
        f.write(f"Record Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Owner: {profile.get('Full Name', 'N/A')}\n")
        f.write(f"Shop: {profile.get('Shop Name', profile.get('DBA (Doing Business As)', 'N/A'))}\n")
        f.write(f"Credentials: {email} / {password}\n")
        f.write(f"Status: {status}\n")
        f.write(f"Final URL: {url}\n")
        f.write("-" * 60 + "\n\n")


def verify_etsy_email(email_to, min_timestamp=None):
    """Connect to admin@audioplexdesigns.com inbox via IMAP and retrieve the Etsy verification URL."""
    import imaplib
    import email as email_module
    from email.policy import default
    import datetime

    print(f"  [IMAP] Checking inbox for Etsy verification email sent to {email_to}...")
    try:
        conn = imaplib.IMAP4_SSL("imap.titan.email", 993, timeout=20)
        conn.login("admin@audioplexdesigns.com", "Dirty2020!")
        status, _ = conn.select("INBOX", readonly=True)
        if status != "OK":
            conn.logout()
            return None

        status, data = conn.uid("search", None, "ALL")
        if status != "OK" or not data or not data[0]:
            conn.logout()
            return None

        uids = data[0].split()
        if not uids:
            conn.logout()
            return None

        for uid in reversed(uids[-30:]):
            status, msg_data = conn.uid("fetch", uid, "(RFC822)")
            if status != "OK":
                continue
            raw = None
            for item in msg_data or []:
                if isinstance(item, tuple) and item[1]:
                    raw = item[1]
                    break
            if not raw:
                continue

            msg = email_module.message_from_bytes(raw, policy=default)

            to_hdr = str(msg.get("To", "")).lower()
            from_hdr = str(msg.get("From", "")).lower()
            subject = str(msg.get("Subject", "")).lower()

            if email_to.lower() not in to_hdr and email_to.lower() not in from_hdr:
                continue

            if "etsy" in from_hdr or "etsy" in subject or "verify" in subject or "confirm" in subject:
                parts = []
                def _walk(payload):
                    if payload.is_multipart():
                        for sub in payload.iter_parts():
                            _walk(sub)
                    else:
                        ct = str(payload.get_content_type() or "")
                        if ct.startswith("text/"):
                            b = payload.get_content()
                            if isinstance(b, bytes):
                                b = b.decode("utf-8", errors="ignore")
                            parts.append(str(b or ""))
                _walk(msg)
                body_txt = " ".join(parts)

                urls = re.findall(r'https://www\.etsy\.com/(?:join|confirm|verify)[^\s"\'<>]*', body_txt)
                if not urls:
                    urls = re.findall(r'https://[^"\s<>]*etsy[^"\s<>]*(?:confirm|verify|join)[^\s"\'<>]*', body_txt)
                if urls:
                    verification_url = urls[0]
                    if verification_url.endswith('.') or verification_url.endswith(','):
                        verification_url = verification_url[:-1]
                    conn.logout()
                    return verification_url
        conn.logout()
    except Exception as e:
        print(f"  [!] IMAP search failed: {e}")
    return None


def main():
    global BRIDGE_URL
    script_start_time = time.time()

    parser = argparse.ArgumentParser(description="Automate Etsy Seller Account Registration via CDP Bridge.")
    parser.add_argument("--profile", type=str,
                        default="pro_account_register/etsy_seller_profile.txt",
                        help="Path to the business profile text file")
    parser.add_argument("--bridge", type=str, default="http://localhost:3005",
                        help="CDP bridge URL (default: http://localhost:3005)")
    parser.add_argument("--dataset", type=str, default="pointclickcare data.txt",
                        help="Path to the user dataset file (default: pointclickcare data.txt)")
    parser.add_argument("--line", type=int, default=None,
                        help="The 1-based line number of user data to use. If omitted, a random line is selected.")
    parser.add_argument("--phone", type=str, default=None,
                        help="Phone number to use for registration")
    parser.add_argument("--resume", action="store_true",
                        help="Resume the registration flow on the currently active tab without resetting the browser.")
    args = parser.parse_args()
    BRIDGE_URL = args.bridge

    print("=" * 60)
    print("ETSY SELLER ACCOUNT REGISTRATION (CDP Bridge)")
    print("=" * 60)

    try:
        profile = parse_business_profile(args.profile)
        print(f"\n[OK] Parsed business profile:")
        print(f"  Shop: {profile.get('Shop Name', profile.get('DBA (Doing Business As)', 'N/A'))}")
        print(f"  Email: {profile.get('Email', 'N/A')}")

        line_idx = args.line - 1 if args.line is not None else None
        user_info, selected_line = parse_dataset_line(args.dataset, line_idx)
        print(f"  [Dataset] Successfully parsed representative details (Row {selected_line + 1}):")
        print(f"    Name: {user_info['first_name']} {user_info['last_name']}")
        print(f"    Address: {user_info['address']}, {user_info['city']}, {user_info['state']} {user_info['zip']}")
        print(f"    DOB: {user_info['dob_str']} (SSN: {user_info['ssn']})")

        profile["Full Name"] = f"{user_info['first_name']} {user_info['last_name']}"
        profile["Representative First Name"] = user_info["first_name"]
        profile["Representative Last Name"] = user_info["last_name"]
        profile["Date of Birth"] = user_info["dob_str"]
        profile["SSN"] = user_info["ssn"]
        profile["Representative Address"] = user_info["address"]
        profile["Representative City"] = user_info["city"]
        profile["Representative State"] = user_info["state"]
        profile["Representative Zip"] = user_info["zip"]

        if args.phone:
            profile["Phone"] = args.phone
            profile["Business Phone"] = args.phone
            profile["Mobile Phone"] = args.phone

        if "Shop Name" not in profile:
            profile["Shop Name"] = profile.get("DBA (Doing Business As)", f"{user_info['first_name']}s Shop")

        print(f"  Owner: {profile.get('Full Name', 'N/A')}")
        print(f"  Shop Name: {profile.get('Shop Name', 'N/A')}")
    except Exception as e:
        print(f"[ERROR] {e}")
        return

    # Verify bridge connection (with auto-launch fallback)
    try:
        from pro_account_register.cdp_helper import ensure_cdp_env
    except ImportError:
        try:
            from cdp_helper import ensure_cdp_env
        except ImportError:
            ensure_cdp_env = None

    if ensure_cdp_env:
        ensure_cdp_env(BRIDGE_URL)

    status = bridge_get("/status")
    if not status or not status.get("connected"):
        print("[ERROR] Cannot connect to CDP bridge at " + BRIDGE_URL)
        print("  Make sure Chrome and the bridge are running:")
        print("    cd devtools-inspector && npm run launch-chrome -- --url https://www.etsy.com/join")
        print("    cd devtools-inspector && npm start")
        return

    print(f"[OK] Connected to CDP bridge: {BRIDGE_URL}")
    url, title = get_page_info()
    print(f"  Current page: {title}")
    print(f"  URL: {url}")

    full_name = profile.get("Full Name", "")
    password = profile.get("Password", "Etsy2025!Secure")
    script_dir = os.path.dirname(os.path.abspath(__file__))
    results_dir = os.path.join(script_dir, "registration_results")
    os.makedirs(results_dir, exist_ok=True)

    if selected_line is not None:
        filename_specific = os.path.join(results_dir, f"etsy_results_line_{selected_line + 1}.txt")
        filename_profile = os.path.join(results_dir, f"etsy_profile_line_{selected_line + 1}.txt")
    else:
        biz_name_clean = re.sub(r'[^a-zA-Z0-9]', '_', profile.get("Shop Name", "unknown")).lower().strip('_')
        filename_specific = os.path.join(results_dir, f"etsy_results_{biz_name_clean}.txt")
        filename_profile = os.path.join(results_dir, f"etsy_profile_{biz_name_clean}.txt")

    filename_unified = os.path.join(results_dir, "etsy_results.txt")

    names = full_name.lower().split()
    if len(names) >= 2:
        email = f"{names[0]}{names[-1]}@audioplexdesigns.com"
    else:
        email = f"{full_name.lower()}@audioplexdesigns.com"
    email = email.replace(" ", "").replace("-", "")

    if not email or not full_name:
        print("[ERROR] Missing Email or Full Name in profile.")
        return

    # Write the initial profile
    try:
        initial_profile_lines = [
            "Etsy Seller Account Registration Details & Business Profile",
            "=" * 60,
            "Business Type: Handmade / Vintage Goods Seller",
            "",
            "--- SHOP DETAILS ---",
            f"Shop Name: {profile.get('Shop Name', 'N/A')}",
            f"Business Type: {profile.get('Business Type', 'Sole Proprietor')}",
            "",
            "--- ACCOUNT REPRESENTATIVE (Owner) ---",
            f"Full Name: {profile.get('Full Name', 'N/A')}",
            f"Date of Birth: {profile.get('Date of Birth', 'N/A')}",
            f"Email: {profile.get('Email', 'N/A')}",
            f"Phone: {profile.get('Phone', '669-250-6085')}",
            f"Personal Address: {profile.get('Representative Address', 'N/A')}",
            "",
            "--- ETSY ACCOUNT CREDENTIALS ---",
            f"Email: {email}",
            f"Password: {password}",
            "Registration Status: Pending Start",
            f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            "=" * 60
        ]
        with open(filename_profile, "w", encoding="utf-8") as f:
            f.write("\n".join(initial_profile_lines))
        print(f"[OK] Initial business profile saved to: {os.path.abspath(filename_profile)}")
    except Exception as e:
        print(f"Warning: failed to save initial profile: {e}")

    # Reset browser for a clean session, then open Etsy join page
    if args.resume:
        print("\nResuming session on the active tab...")
    else:
        print("\nResetting browser for a clean session...")
        bridge_reset_browser()
        time.sleep(1)
        print("Opening Etsy registration in a new tab...")
        result = bridge_open_new_tab("https://www.etsy.com/join")
        if result and result.get("ok"):
            print(f"  [OK] New tab opened (tabId: {result.get('tabId')})")
        else:
            bridge_navigate_cdp("https://www.etsy.com/join")
        time.sleep(5)

    url, title = get_page_info()
    print(f"\nPage: {title}")

    if not args.resume:
        # Check visible inputs
        inputs = dump_visible_inputs()
        print(f"Visible inputs: {len(inputs)}")
        for inp in inputs:
            print(f"  <{inp['tag']}> id='{inp['id']}' name='{inp['name']}' type='{inp['type']}' ph='{inp.get('placeholder','')}' dt='{inp.get('dataTestId','')}'")

        # ===== STEP 1: Fill Registration Form =====
        print("\n--- STEP 1: Fill Registration Form ---")

        # Email
        print(f"  Filling email: {email}")
        filled_email = False
        for sel in ['#join_neu_email_field', 'input[name="email"]', 'input[type="email"]',
                      'input[placeholder*="mail"]', 'input[placeholder*="Email"]',
                      '#email', 'input[name="join_neu_email_field"]']:
            if fill_field(sel, email):
                print(f"    Filled via selector: {sel}")
                filled_email = True
                break
        if not filled_email:
            print("    [!] Could not find email field by selector, trying by placeholder...")
            bridge_eval(f"""
            (() => {{
                const inputs = Array.from(document.querySelectorAll('input'));
                const emailInput = inputs.find(el => {{
                    const ph = (el.placeholder || '').toLowerCase();
                    const nm = (el.name || '').toLowerCase();
                    const tp = (el.type || '').toLowerCase();
                    return el.offsetWidth > 0 && el.offsetHeight > 0 &&
                           (ph.includes('mail') || nm.includes('mail') || tp === 'email');
                }});
                if (emailInput) {{
                    emailInput.focus();
                    emailInput.value = '{email.replace("'", "\\'")}';
                    emailInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    emailInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    emailInput.dispatchEvent(new Event('blur', {{ bubbles: true }}));
                    return 'FILLED';
                }}
                return 'NOT_FOUND';
            }})()
            """)

        time.sleep(0.5)

        # First Name
        first_name = profile.get("Representative First Name", full_name.split()[0] if full_name else "")
        print(f"  Filling first name: {first_name}")
        for sel in ['#join_neu_first_name_field', 'input[name="first_name"]',
                      'input[placeholder*="irst"]', '#first_name']:
            if fill_field(sel, first_name):
                print(f"    Filled via selector: {sel}")
                break

        time.sleep(0.5)

        # Password
        print(f"  Filling password: {'*' * len(password)}")
        for sel in ['#join_neu_password_field', 'input[name="password"]',
                      'input[type="password"]', 'input[placeholder*="assword"]',
                      '#password']:
            if fill_field(sel, password):
                print(f"    Filled via selector: {sel}")
                break

        time.sleep(1)

        # Verify fields are filled
        verification = bridge_eval("""
        JSON.stringify({
            email: document.querySelector('#join_neu_email_field, input[name="email"], input[type="email"]')?.value || '',
            firstName: document.querySelector('#join_neu_first_name_field, input[name="first_name"]')?.value || '',
            password: document.querySelector('#join_neu_password_field, input[name="password"], input[type="password"]')?.value?.length || 0
        })
        """)
        print(f"  Verification: {verification}")

        # ===== STEP 2: Submit Registration =====
        print("\n--- STEP 2: Submit Registration ---")
        print("[!] NOTE: CAPTCHA may appear — solve it manually in the browser window if needed.")

        clicked = False
        for sel in ['button[data-testid="register-button"]', 'button[type="submit"]',
                      'button[name="register_attempt"]', '#join_neu_create_account_btn',
                      'button[data-testid="register"]']:
            if click_element(sel):
                print(f"  Submit clicked via: {sel}")
                clicked = True
                break
        if not clicked:
            for btn_text in ["Register", "Sign up", "Create account", "Join", "Continue"]:
                if click_by_text(btn_text, "button", exact=False):
                    print(f"  Clicked '{btn_text}' by text")
                    clicked = True
                    break
        if not clicked:
            click_element_cdp('button[type="submit"]')
            clicked = True

        # Wait for CAPTCHA or page transition
        print("\nWaiting for page transition...")
        transitioned = False
        for wait_i in range(36):  # Up to 3 minutes
            time.sleep(5)
            new_url, new_title = get_page_info()
            body = get_body_text().lower()

            has_captcha = bridge_eval("""
            (() => {
                const iframes = document.querySelectorAll('iframe');
                for (const f of iframes) {
                    if (f.src && (f.src.includes('hcaptcha') || f.src.includes('recaptcha') || f.src.includes('grecaptcha') || f.src.includes('captcha'))) {
                        const rect = f.getBoundingClientRect();
                        const style = window.getComputedStyle(f);
                        const isVisible = rect.width > 50 && rect.height > 50 &&
                                          style.display !== 'none' && style.visibility !== 'hidden';
                        if (isVisible) return true;
                    }
                }
                if (document.querySelector('.g-recaptcha') || document.querySelector('[data-sitekey]')) return true;
                return false;
            })()
            """)

            if has_captcha:
                if wait_i == 0:
                    print("\n  [!] CAPTCHA DETECTED — Please solve it in the browser window!")
                print(f"  Waiting for CAPTCHA solve... ({(wait_i+1)*5}s)")
                continue

            if "/join" not in new_url.lower():
                print(f"\n  Page transitioned to: {new_url}")
                print(f"  Title: {new_title}")
                transitioned = True
                break

            # Check for email verification
            if "verify" in body or ("email" in body and "check" in body) or "confirm your email" in body:
                print(f"\n  [!] EMAIL VERIFICATION REQUIRED — Check inbox for {email}")
                print(f"  Waiting... ({(wait_i+1)*5}s)")
                continue

            print(f"  Still on registration page... ({(wait_i+1)*5}s)")

        if not transitioned:
            print("  [!] Timeout waiting for page transition.")

        time.sleep(3)
        url, title = get_page_info()
        print(f"\nCurrent: {title} ({url})")

        # ===== EMAIL VERIFICATION =====
        print("\n--- Starting Email Verification ---")
        print(f"Polling IMAP for verification email sent to {email}...")
        email_verification_url = None
        for check_email_i in range(30):  # Check for 5 minutes
            email_verification_url = verify_etsy_email(email, script_start_time)
            if email_verification_url:
                print(f"  [OK] Found verification URL: {email_verification_url}")
                break
            print(f"  Verification email not found yet. Retrying in 10s... ({check_email_i+1}/30)")
            time.sleep(10)

        if email_verification_url:
            print("Navigating to verification URL...")
            bridge_navigate_cdp(email_verification_url)
            print("Waiting 10 seconds for verification page to load...")
            time.sleep(10)

            print("Checking for email verification buttons on the page...")
            clicked_verify_confirm = bridge_eval("""
            (() => {
                const targets = ["verify", "confirm", "verify email", "confirm email", "continue", "get started", "done"];
                const els = Array.from(document.querySelectorAll('button, a, [role="button"]'));
                for (const target of targets) {
                    const el = els.find(e => {
                        const rect = e.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0 &&
                               e.textContent.trim().toLowerCase().includes(target);
                    });
                    if (el) {
                        el.click();
                        return 'CLICKED_' + target;
                    }
                }
                return 'NONE';
            })()
            """)
            print(f"  Email verification confirm click result: {clicked_verify_confirm}")
            time.sleep(10)
        else:
            print("  [!] WARNING: Etsy email verification URL not found. Proceeding with registration anyway.")

        # ===== Check if we reached the Etsy home/dashboard =====
        print("Navigating to Etsy home to check account status...")
        bridge_navigate_cdp("https://www.etsy.com/")
        time.sleep(10)

    # ===== STEP 3: Seller Onboarding / Shop Setup =====
    print("\n" + "=" * 50)
    print("ETSY SELLER ONBOARDING FLOW")
    print("=" * 50)

    for step_num in range(1, 45):
        time.sleep(4)
        url, title = get_page_info()

        save_screenshot(os.path.join(results_dir, f"debug_etsy_step_{step_num}.png"))

        # Check for success indicators
        if "you're in" in get_body_text().lower() or "sell on etsy" in title.lower() or "/sell" in url.lower() or "shop manager" in url.lower():
            print("\n[OUTCOME] [OK] Successfully created Etsy seller account!")
            save_details(filename_specific, filename_unified, profile, email, password, "Account Created / Seller Onboarding Started",
                        url, title, profile_path=filename_profile)
            break

        # Try to navigate to seller dashboard
        if step_num == 1 and not args.resume:
            print("\nNavigating to Etsy Seller Dashboard...")
            bridge_navigate_cdp("https://www.etsy.com/sell")
            time.sleep(5)
            url, title = get_page_info()

        if "sell on etsy" in get_body_text().lower() or "open your shop" in get_body_text().lower():
            print("  >> Seller dashboard detected. Clicking 'Open your shop' or 'Get started'...")
            for btn_text in ["Open your shop", "Get started", "Start selling", "Continue", "Next"]:
                if click_by_text(btn_text, "button,a", exact=False):
                    print(f"  >> Clicked '{btn_text}'")
                    break
            time.sleep(5)

        body = get_body_text()
        body_lower = body.lower()

        print(f"\n--- Onboarding Step {step_num} ---")
        print(f"  URL: {url}")
        print(f"  Title: {title}")

        inputs = dump_visible_inputs()
        print(f"  Visible inputs: {len(inputs)}")
        for inp in inputs:
            print(f"    <{inp['tag']}> id='{inp['id']}' name='{inp['name']}' "
                  f"type='{inp['type']}' ph='{inp['placeholder']}' "
                  f"dt='{inp.get('dataTestId','')}'")

        # Auto-fill known fields
        filled_any = False
        for inp in inputs:
            iid = inp["id"]
            iname = inp["name"]
            iph = inp.get("placeholder", "")
            ial = inp.get("ariaLabel", "")
            idt = inp.get("dataTestId", "")
            combined = f"{iid} {iname} {idt} {ial} {iph}".lower()
            selector = f'[id="{iid}"]' if iid else f"[name='{iname}']" if iname else None

            if not selector:
                continue

            if inp.get("type") in ["radio", "checkbox"]:
                continue

            # Shop name
            if any(k in combined for k in ["shop_name", "shop-name", "store_name", "store-name", "shop name"]):
                val = profile.get("Shop Name", profile.get("DBA (Doing Business As)", ""))
                if val:
                    print(f"    >> Filling shop name: {val}")
                    fill_field(selector, val)
                    filled_any = True

            # First name
            elif any(k in combined for k in ["first_name", "first-name", "firstname", "first name"]):
                val = profile.get("Representative First Name", profile.get("Full Name", "").split()[0])
                print(f"    >> Filling first name: {val}")
                fill_field(selector, val)
                filled_any = True

            # Last name
            elif any(k in combined for k in ["last_name", "last-name", "lastname", "last name"]):
                val = profile.get("Representative Last Name", " ".join(profile.get("Full Name", "").split()[1:]))
                print(f"    >> Filling last name: {val}")
                fill_field(selector, val)
                filled_any = True

            # Email
            elif any(k in combined for k in ["email"]) and "confirm" not in combined:
                print(f"    >> Filling email: {email}")
                fill_field(selector, email)
                filled_any = True

            # Phone
            elif any(k in combined for k in ["phone", "telephone", "mobile"]):
                val = (profile.get("Mobile Phone") or profile.get("Phone") or "").replace("-", "")
                if val:
                    print(f"    >> Filling phone: {val}")
                    fill_field(selector, val)
                    filled_any = True

            # Address
            elif any(k in combined for k in ["address_line1", "address-line1", "street_address", "line1", "address1", "address"]):
                val = profile.get("Representative Address", profile.get("Personal Address", ""))
                print(f"    >> Filling address: {val}")
                fill_field(selector, val)
                filled_any = True

            # City
            elif any(k in combined for k in ["address_city", "address-city", "city"]):
                val = profile.get("Representative City", "Hayward")
                print(f"    >> Filling city: {val}")
                fill_field(selector, val)
                filled_any = True

            # ZIP
            elif any(k in combined for k in ["address_zip", "address-zip", "postal_code", "postal-code", "zip"]):
                val = profile.get("Representative Zip", "94545")
                print(f"    >> Filling zip: {val}")
                fill_field(selector, val)
                filled_any = True

            # State
            elif any(k in combined for k in ["state", "region"]):
                val = profile.get("Representative State", "CA")
                print(f"    >> Filling state: {val}")
                fill_field(selector, val)
                filled_any = True

            # DOB
            elif any(k in combined for k in ["dob", "date_of_birth", "date-of-birth", "birthday", "birth"]):
                dob = profile.get("Date of Birth", "")
                val = dob.replace("/", "")
                print(f"    >> Filling DOB: {dob}")
                fill_field(selector, val)
                filled_any = True

            # SSN
            elif any(k in combined for k in ["ssn", "social_security", "social-security", "id_number"]) and "last" not in combined:
                val = profile.get("SSN", "").replace("-", "")
                if val:
                    print(f"    >> Filling SSN: ***-**-{val[-4:]}")
                    fill_field(selector, val)
                    filled_any = True

            # SSN last 4
            elif "ssn" in combined and "last" in combined:
                val = profile.get("SSN", "").replace("-", "")[-4:]
                print(f"    >> Filling SSN last 4: {val}")
                fill_field(selector, val)
                filled_any = True

            # Bank / payment info
            elif any(k in combined for k in ["routing", "routing_number", "account_number", "account-number"]):
                print("    >> Leaving bank/payment details blank for manual entry")

        # Handle checkboxes (agreements, consents)
        clicked_cb = bridge_eval("""
        (() => {
            const checkboxes = Array.from(document.querySelectorAll('input[type="checkbox"]'));
            for (const cb of checkboxes) {
                if (cb.checked) continue;
                const label = document.querySelector(`label[for="${cb.id}"]`) || cb.closest('label') || cb.parentElement;
                if (label) {
                    const txt = label.textContent.toLowerCase();
                    if (txt.includes('agree') || txt.includes('confirm') || txt.includes('accept') ||
                        txt.includes('terms') || txt.includes('policy') || txt.includes('acknowledge')) {
                        cb.click();
                        return 'CLICKED_CHECKBOX_' + txt.substring(0, 30).trim();
                    }
                }
            }
            return 'NONE';
        })()
        """)
        if clicked_cb != 'NONE':
            print(f"  >> Auto-checked checkbox: {clicked_cb}")
            time.sleep(1.5)

        # Handle country/currency selection
        if "country" in body_lower and "select" in body_lower:
            print("  >> Country selection page — selecting United States")
            country_clicked = bridge_eval("""
            (() => {
                const options = Array.from(document.querySelectorAll('option, select, [role="option"], [role="combobox"], button'));
                const us = options.find(e => {
                    const txt = e.textContent.trim().toLowerCase();
                    return txt === 'united states' || txt === 'us' || txt === 'united states of america';
                });
                if (us) {
                    if (us.tagName === 'OPTION') {
                        us.selected = true;
                        us.parentElement.dispatchEvent(new Event('change', {bubbles: true}));
                        return 'SELECTED_US';
                    } else {
                        us.click();
                        return 'CLICKED_US';
                    }
                }
                return 'NOT_FOUND';
            })()
            """)
            print(f"  Country selection result: {country_clicked}")
            time.sleep(2)

        # Handle shop preferences (language, currency, shipping region)
        if any(k in body_lower for k in ["shop preferences", "language", "currency", "shipping"]):
            print("  >> Shop preferences page — selecting defaults")
            # Try English
            click_by_text("English", "option,li,button,label,span", exact=False)
            time.sleep(0.5)
            # Try USD
            click_by_text("USD", "option,li,button,label,span", exact=False)
            time.sleep(1)

        # Handle "What do you sell" / category selection
        if any(k in body_lower for k in ["what do you", "what will you sell", "category", "which of these"]):
            print("  >> Category/what-do-you-sell page — selecting options")
            for category in ["handmade", "vintage", "craft supplies", "jewelry", "clothing", "art", "home decor"]:
                if click_by_text(category, "label,button,div,span,input", exact=False):
                    print(f"  >> Selected: {category}")
                    break
            time.sleep(1)

        # Click Continue/Next/Submit
        time.sleep(1)
        continued = False
        for btn_text in ["Get started", "Open your shop", "Save and continue", "Save",
                         "Submit", "Next", "Continue", "Done", "Finish", "Start selling"]:
            if click_by_text(btn_text, "button,a", exact=True):
                print(f"  >> Clicked exact '{btn_text}'")
                continued = True
                break

        if not continued:
            for btn_text in ["Get started", "Open your shop", "Save and continue", "Save",
                             "Submit", "Next", "Continue", "Done", "Finish"]:
                if click_by_text(btn_text, "button,a", exact=False):
                    print(f"  >> Clicked contains '{btn_text}'")
                    continued = True
                    break

        if not continued:
            for dt in ["next-button", "continue-button", "submit-button", "save-button", "done-button"]:
                if click_element(f'button[data-testid="{dt}"], a[data-testid="{dt}"]'):
                    print(f"  >> Clicked data-testid='{dt}'")
                    continued = True
                    break

        if not continued:
            print("  [!] No Continue/Submit button — may need manual action")

        time.sleep(3)

        # Check for completion
        new_url, _ = get_page_info()
        new_body = get_body_text().lower()

        is_dashboard = any(p in new_url.lower() for p in ["/sell", "/shop-manager", "/your/shops", "/dashboard"])
        is_success = "congratulations" in new_body or "your shop is" in new_body or "you're all set" in new_body or "shop is live" in new_body

        if is_success:
            print("\n[OUTCOME] [OK] Etsy seller account created — shop setup complete!")
            save_details(filename_specific, filename_unified, profile, email, password, "Shop Created / Setup Complete",
                        new_url, title, profile_path=filename_profile)
            break
        elif is_dashboard and step_num > 3:
            print(f"\n[OUTCOME] [OK] Reached Etsy Seller Dashboard — Account setup complete!")
            save_details(filename_specific, filename_unified, profile, email, password, "Account Created / Dashboard Reached",
                        new_url, title, profile_path=filename_profile)
            break

    else:
        print("\n[!] Reached max steps. Saving current state.")
        save_details(filename_specific, filename_unified, profile, email, password, "Onboarding Incomplete", url, title, profile_path=filename_profile)

    print(f"\n[OK] Details saved to: {os.path.abspath(filename_specific)}")
    print("Chrome remains open for manual inspection.")


if __name__ == "__main__":
    main()
