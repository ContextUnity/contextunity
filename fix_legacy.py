import os
import re

# 1. Prune contextcore/src/contextcore/security/__init__.py
sec_init = "services/contextcore/src/contextcore/security/__init__.py"
with open(sec_init, "r") as f:
    lines = f.readlines()
new_lines = []
skip = False
for line in lines:
    if "from .guard import" in line:
        skip = True
        continue
    if skip and ")" in line:
        skip = False
        continue
    if skip:
        continue
    if (
        "SecurityGuard" in line
        or "SecurityConfig" in line
        or "GuardResult" in line
        or "get_security_guard" in line
        or "reset_security_guard" in line
        or "shield_status" in line
    ):
        continue
    new_lines.append(line)
with open(sec_init, "w") as f:
    f.writelines(new_lines)

# 2. Prune contextcore/src/contextcore/__init__.py
core_init = "services/contextcore/src/contextcore/__init__.py"
with open(core_init, "r") as f:
    text = f.read()
# Replace imports from .security
text = re.sub(r"GuardResult,[\s\n]*", "", text)
text = re.sub(r"SecurityConfig,[\s\n]*", "", text)
text = re.sub(r"SecurityGuard,[\s\n]*", "", text)
text = re.sub(r"get_security_guard,[\s\n]*", "", text)
text = re.sub(r"reset_security_guard,[\s\n]*", "", text)
text = re.sub(r"shield_status,[\s\n]*", "", text)
text = re.sub(r'"SecurityConfig",[\s\n]*', "", text)
text = re.sub(r'"SecurityGuard",[\s\n]*', "", text)
text = re.sub(r'"GuardResult",[\s\n]*', "", text)
text = re.sub(r'"get_security_guard",[\s\n]*', "", text)
text = re.sub(r'"reset_security_guard",[\s\n]*', "", text)
text = re.sub(r'"shield_status",[\s\n]*', "", text)
with open(core_init, "w") as f:
    f.write(text)

# 3. Clean contextcore/tests/test_security.py
ts_path = "services/contextcore/tests/test_security.py"
with open(ts_path, "r") as f:
    text = f.read()

text = re.sub(r"class TestSecurityConfig:.*?# ── check_permission", "# ── check_permission", text, flags=re.DOTALL)
text = re.sub(r"GuardResult,[\s\n]*", "", text)
text = re.sub(r"SecurityConfig,[\s\n]*", "", text)
text = re.sub(r"SecurityGuard,[\s\n]*", "", text)
text = re.sub(r"get_security_guard,[\s\n]*", "", text)
text = re.sub(r"reset_security_guard,[\s\n]*", "", text)
text = re.sub(r"shield_status,[\s\n]*", "", text)

with open(ts_path, "w") as f:
    f.write(text)

# 4. Clean contextrouter/tests/unit/test_service_contracts.py
tsc_path = "services/contextrouter/tests/unit/test_service_contracts.py"
with open(tsc_path, "r") as f:
    text = f.read()
text = re.sub(
    r"# 4\. SecurityGuard Contract.*?class TestTokenVerification:",
    "class TestTokenVerification:",
    text,
    flags=re.DOTALL,
)
text = re.sub(r"5\. SecurityGuard correctly delegates to Shield.*?\n", "", text)
with open(tsc_path, "w") as f:
    f.write(text)

# 5. Clean contextbrain/src/contextbrain/__init__.py
cb_init = "services/contextbrain/src/contextbrain/core/__init__.py"
if os.path.exists(cb_init):
    with open(cb_init, "r") as f:
        text = f.read()
    text = re.sub(r"from \.tokens import .*?\n", "", text)
    with open(cb_init, "w") as f:
        f.write(text)
