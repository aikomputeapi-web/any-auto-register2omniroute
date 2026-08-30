import sys
import os
import time
from typing import Optional
from core.base_platform import BasePlatform, Account, AccountStatus, RegisterConfig
from core.base_mailbox import BaseMailbox
from core.registry import register

@register
class EtsyPlatform(BasePlatform):
    name = "etsy"
    display_name = "Etsy"
    version = "1.0.0"
    supported_executors = ["headed"]

    def __init__(self, config: Optional[RegisterConfig] = None, mailbox: Optional[BaseMailbox] = None):
        super().__init__(config or RegisterConfig())
        self.mailbox = mailbox

    def register(self, email: str, password: Optional[str] = None) -> Account:
        extra = self.config.extra or {}
        profile = str(extra.get("profile", "pro_account_register/etsy_seller_profile.txt"))
        bridge = str(extra.get("bridge", "http://localhost:3005"))

        old_argv = sys.argv
        sys.argv = [
            "register_etsy.py",
            "--profile", profile,
            "--bridge", bridge
        ]

        log = getattr(self, "_log_fn", print)
        log(f"Starting Etsy registration using profile {profile} and bridge {bridge}...")
        from core.base_platform import LogRedirector
        with LogRedirector(log) as redirector:
            try:
                from pro_account_register import register_etsy
                import importlib
                importlib.reload(register_etsy)

                register_etsy._log_fn = log

                register_etsy.main()
            except Exception as e:
                log(f"Error executing Etsy script: {e}")
                raise e
            finally:
                sys.argv = old_argv

        if redirector.has_error:
            raise RuntimeError("Etsy script reported errors during execution.")

        registered_email = email or ""
        registered_password = password or ""
        extra_info = {}

        pro_register_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "pro_account_register")
        results_dir = os.path.join(pro_register_dir, "registration_results")
        if os.path.exists(results_dir):
            try:
                etsy_files = [
                    os.path.join(results_dir, f)
                    for f in os.listdir(results_dir)
                    if f.startswith("etsy_results") and f.endswith(".txt")
                ]
                if etsy_files:
                    latest_file = max(etsy_files, key=os.path.getmtime)
                    if time.time() - os.path.getmtime(latest_file) < 60:
                        with open(latest_file, "r", encoding="utf-8") as f:
                            for line in f:
                                line = line.strip()
                                if "Username (Email):" in line:
                                    registered_email = line.split(":", 1)[1].strip()
                                elif "Password:" in line:
                                    registered_password = line.split(":", 1)[1].strip()
                                elif "Status:" in line:
                                    extra_info["status"] = line.split(":", 1)[1].strip()
            except Exception as e:
                log(f"Warning: failed to parse etsy details: {e}")

        return Account(
            platform="etsy",
            email=registered_email,
            password=registered_password,
            status=AccountStatus.REGISTERED,
            extra=extra_info
        )

    def check_valid(self, account: Account) -> bool:
        return True
