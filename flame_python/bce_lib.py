#-------------------------------------
# BCE - Shared Library
#
# BCE VERSION 1.1.0-beta4
#
#-------------------------------------

import flame  # type: ignore

import glob
import math
import os
import re
import json
import time
import struct
import datetime
import html
import subprocess
import sys
import tempfile
import socket
import shutil
import signal
from pathlib import PurePosixPath

import pyflame_lib_bce as ui


#-------------------------------------
# Constants / Defaults
#-------------------------------------


# ------------------------------------------------
# BCE library identity
# ------------------------------------------------

SCRIPT_NAME = "BCE"
SCRIPT_VERSION = "1.1.0-beta4"

# ------------------------------------------------
# BCE install paths
# ------------------------------------------------

SCRIPT_PATH = "/opt/Autodesk/shared/python/BCE"
RUNNER_PY = SCRIPT_PATH + "/bce_runner.py"

# Where BCE keeps config, jobs, templates and cloud tools: the installer writes it into
# bce_home_location.txt beside these hooks. ~ and $USER are allowed, so one line can serve a
# whole shop (/mnt/nas/$USER/bce). No file = ~/bce, as before.
BCE_HOME = os.path.expanduser("~/bce")
BCE_HOME_FILE = os.path.join(SCRIPT_PATH, "bce_home_location.txt")
if os.path.isfile(BCE_HOME_FILE):
    with open(BCE_HOME_FILE, "r", encoding="utf-8") as f:
        _line = f.read().strip()
    if _line:
        BCE_HOME = os.path.expanduser(os.path.expandvars(_line))

CONFIG_DIR = os.path.join(BCE_HOME, "config")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

# ------------------------------------------------
# BCE default config values
# ------------------------------------------------

DEFAULT_WORK_ROOT = os.path.join(BCE_HOME, "bce_jobs")
DEFAULT_TEMPLATES_DIR = os.path.join(BCE_HOME, "templates")
DEFAULT_DONE_SOUND = os.path.join(BCE_HOME, "sounds", "bce_drum_sound.wav")
DEFAULT_FAIL_SOUND = os.path.join(BCE_HOME, "sounds", "bce_fail.wav")
TEMPLATES_DIR = DEFAULT_TEMPLATES_DIR
DEFAULT_BACKEND_MODE = "local"
DEFAULT_LAN_PORT = "8188"
DEFAULT_CLOUD_URL = "https://cloud.comfy.org"

_CONFIG_MISSING_WARNED = False

# ------------------------------------------------
# Flame UI colors for compass nodes
# ------------------------------------------------

BCE_COLOR_PREP = (0.192, 0.326, 0.377)      # blue like serenity
BCE_COLOR_LAUNCHED = (0.507, 0.467, 0.232)      #yellow like a post-it
BCE_COLOR_DONE = (0.215, 0.400, 0.235)      # green, ready for Results Import
BCE_COLOR_FAILED = (0.260, 0.085, 0.085)      # red, read runner.log
BCE_COLOR_IMPORTED = (0.230, 0.230, 0.230)      #grey like tired of working, done
BCE_COLOR_CANCELLED = (0.420, 0.250, 0.110)      # orange, stopped by the artist



#-------------------------------------
# Console helper
#-------------------------------------

# Show a BCE message in Flame, with print fallback outside Flame UI
# Consumes text/severity; affects console output only
def msg(text, level="info", timeout=5):
    try:
        flame.messages.show_in_console(f"[BCE] {text}", level, timeout)
    except Exception:
        print(f"[BCE] {text}")


BCE_DEBUG = 0  # set to 1 to enable verbose output

def dbg(text):
    if BCE_DEBUG:
        print(f"[BCE] {text}")


#-------------------------------------
# Setup UI (Main menu)
#-------------------------------------

# Open BCE configuration UI from the main menu
# Consumes optional Flame selection; shows setup window
def setup(selection=None, *args, **kwargs):
    BCESetupUI().show()


# Build and manage the BCE configuration dialog
# Consumes stored config; writes config when Save is pressed
class BCESetupUI:
    def __init__(self):
        self.cfg = load_config()
        self.window = None

        self.work_root_entry = None
        self.templates_entry = None

        self.comfy_root_entry = None
        self.comfy_py_entry = None

        self.lan_host_entry = None
        self.lan_port_entry = None

        self.cloud_url_entry = None
        self.cloud_deployment_entry = None
        self.cloud_api_key_entry = None

        self.done_sound_btn = None
        self.done_sound_entry = None
        self.fail_sound_btn = None
        self.fail_sound_entry = None

        self.local_btn = None
        self.lan_btn = None
        self.cloud_btn = None

    def show(self):
        self._build()
        self.window.show()

    def _build(self):
        def set_mode(mode):
            self.local_btn.setChecked(mode == "local")
            self.lan_btn.setChecked(mode == "lan")
            self.cloud_btn.setChecked(mode == "cloud")

        def on_save():
            self.cfg["work_root"] = self.work_root_entry.text().strip()
            self.cfg["templates_dir"] = self.templates_entry.text().strip()

            # local comfy
            self.cfg["comfy_root"] = self.comfy_root_entry.text().strip()
            self.cfg["comfy_py"] = self.comfy_py_entry.text().strip()
            # A folder without main.py (one level too high) or no Python yet: look once. A Python
            # typed by hand stays. Warn, never refuse (cloud-only users leave both blank).
            root_ok = os.path.isfile(os.path.join(os.path.expanduser(self.cfg["comfy_root"]), "main.py"))
            if self.cfg["comfy_root"] and not (root_ok and self.cfg["comfy_py"]):
                comfy_root, comfy_py, note = find_local_comfy(self.cfg["comfy_root"])
                self.cfg["comfy_root"] = comfy_root or self.cfg["comfy_root"]
                self.cfg["comfy_py"] = self.cfg["comfy_py"] or comfy_py
                if not comfy_root or not self.cfg["comfy_py"]:
                    msg(note, "warning", 10)

            # lan
            self.cfg["lan_host"] = self.lan_host_entry.text().strip()
            self.cfg["lan_port"] = self.lan_port_entry.text().strip()

            # cloud
            self.cfg["cloud_url"] = self.cloud_url_entry.text().strip()
            self.cfg["cloud_deployment_id"] = self.cloud_deployment_entry.text().strip()
            self.cfg["cloud_api_key"] = self.cloud_api_key_entry.text().strip()

            # sounds
            self.cfg["done_sound_on"] = self.done_sound_btn.isChecked()
            self.cfg["done_sound"] = self.done_sound_entry.text().strip()
            self.cfg["fail_sound_on"] = self.fail_sound_btn.isChecked()
            self.cfg["fail_sound"] = self.fail_sound_entry.text().strip()

            if self.local_btn.isChecked():
                self.cfg["backend_mode"] = "local"
            elif self.lan_btn.isChecked():
                self.cfg["backend_mode"] = "lan"
            else:
                self.cfg["backend_mode"] = "cloud"

            normalize_config_paths(self.cfg)
            save_config(self.cfg)
            ensure_work_root(self.cfg["work_root"])

            msg(f"saved config: {CONFIG_PATH}", "info", 6)
            dbg(f"work root ready: {self.cfg['work_root']}")
            self.window.close()

        self.window = ui.PyFlameWindow(
            title=f"{SCRIPT_NAME} Setup <small>{SCRIPT_VERSION}",
            return_pressed=on_save,
            line_color=ui.LineColor.BLUE,
            grid_layout_columns=6,
            grid_layout_rows=20,
        )

        self.work_root_entry = ui.PyFlameEntry(
            text=self.cfg.get("work_root", DEFAULT_WORK_ROOT)
        )
        self.templates_entry = ui.PyFlameEntry(
            text=self.cfg.get("templates_dir", DEFAULT_TEMPLATES_DIR)
        )

        # Browse to the Comfy install folder; BCE then finds main.py and Comfy's Python itself.
        # pyflame_lib runs connect after its browser closes, so the fields fill in straight away.
        def on_comfy_browsed():
            comfy_root, comfy_py, note = find_local_comfy(self.comfy_root_entry.text().strip())
            if comfy_root:
                self.comfy_root_entry.setText(comfy_root)
            if comfy_py:
                self.comfy_py_entry.setText(comfy_py)
            msg(note, "info" if comfy_py else "warning", 10)

        self.comfy_root_entry = ui.PyFlameLineEditFileBrowser(
            text=self.cfg.get("comfy_root") or "",
            browser_type=ui.BrowserType.DIRECTORY,
            browser_title="Select Comfy Install Folder",
            browser_window_to_hide=[self.window],
            connect=on_comfy_browsed,
        )
        self.comfy_py_entry = ui.PyFlameEntry(
            text=self.cfg.get("comfy_py") or "",
            placeholder_text="filled in when you Browse to Comfy",
        )

        self.lan_host_entry = ui.PyFlameEntry(text=self.cfg.get("lan_host", ""))
        self.lan_port_entry = ui.PyFlameEntry(text=self.cfg.get("lan_port", "8188"))

        self.cloud_url_entry = ui.PyFlameEntry(
            text=self.cfg.get("cloud_url", DEFAULT_CLOUD_URL)
        )
        # Comfy Build deployment (dep-...), for the LTX nodes. Not needed for stock Comfy Cloud.
        self.cloud_deployment_entry = ui.PyFlameEntry(
            text=self.cfg.get("cloud_deployment_id", ""),
            placeholder_text="paste the deployment URL from platform.comfy.org",
        )
        # The key shows as dots (screen shares, over-the-shoulder). The toggle in the label column
        # reveals it to check a paste; it sits there so the key keeps the full row width.
        self.cloud_api_key_entry = ui.PyFlameEntry(
            text=self.cfg.get("cloud_api_key", "")
        )
        self.cloud_api_key_entry.setEchoMode(ui.QtWidgets.QLineEdit.EchoMode.Password)
        key_show_btn = ui.PyFlamePushButton(
            text="API Key (show)",
            button_checked=False,
            connect=lambda: self.cloud_api_key_entry.setEchoMode(
                ui.QtWidgets.QLineEdit.EchoMode.Normal if key_show_btn.isChecked()
                else ui.QtWidgets.QLineEdit.EchoMode.Password
            ),
        )

        # Browse (or a click on the path) picks your own .wav in Flame's browser; the button turns the sound on or off.
        self.done_sound_btn = ui.PyFlamePushButton(text="Done Sound", button_checked=self.cfg.get("done_sound_on", True))
        self.done_sound_entry = ui.PyFlameLineEditFileBrowser(
            text=self.cfg.get("done_sound", DEFAULT_DONE_SOUND),
            browser_ext=["wav"],
            browser_title="Select Done Sound",
            browser_window_to_hide=[self.window],
            connect=lambda: None,  # pyflame_lib refuses None here, whatever its docs say
        )
        self.fail_sound_btn = ui.PyFlamePushButton(text="Fail Sound", button_checked=self.cfg.get("fail_sound_on", True))
        self.fail_sound_entry = ui.PyFlameLineEditFileBrowser(
            text=self.cfg.get("fail_sound", DEFAULT_FAIL_SOUND),
            browser_ext=["wav"],
            browser_title="Select Fail Sound",
            browser_window_to_hide=[self.window],
            connect=lambda: None,  # pyflame_lib refuses None here, whatever its docs say
        )

        # Browse fires the path's own click, so both open the same Flame browser.
        done_browse_btn = ui.PyFlameButton(text="Browse", connect=lambda: self.done_sound_entry.clicked.emit())
        fail_browse_btn = ui.PyFlameButton(text="Browse", connect=lambda: self.fail_sound_entry.clicked.emit())
        comfy_browse_btn = ui.PyFlameButton(text="Browse", connect=lambda: self.comfy_root_entry.clicked.emit())

        mode = self.cfg.get("backend_mode", "local")

        save_btn = ui.PyFlameButton(text="Save", connect=on_save, color=ui.Color.BLUE)
        cancel_btn = ui.PyFlameButton(text="Cancel", connect=self.window.close)

        gl = self.window.grid_layout

        # ------------------------------------------------
        # BCE  Config
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text="BCE Config", style=ui.Style.UNDERLINE), 0, 0, 1, 6)
        gl.addWidget(ui.PyFlameLabel(text="Work Root"), 1, 0)
        gl.addWidget(self.work_root_entry, 1, 1, 1, 5)
        gl.addWidget(ui.PyFlameLabel(text="Templates Dir"), 2, 0)
        gl.addWidget(self.templates_entry, 2, 1, 1, 5)



        # ------------------------------------------------
        # Rendering Method
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text="Rendering Method", style=ui.Style.UNDERLINE), 3, 0, 1, 6)

        self.local_btn = ui.PyFlamePushButton(
            text="Local",
            button_checked=(mode == "local"),
            connect=lambda: set_mode("local"),
        )

        self.lan_btn = ui.PyFlamePushButton(
            text="LAN",
            button_checked=(mode == "lan"),
            connect=lambda: set_mode("lan"),
        )

        self.cloud_btn = ui.PyFlamePushButton(
            text="Cloud",
            button_checked=(mode == "cloud"),
            connect=lambda: set_mode("cloud"),
        )

        gl.addWidget(self.local_btn, 4, 0)
        gl.addWidget(ui.PyFlameLabel(text="<i> This Machine</i>"), 4, 1, 1, 5)

        gl.addWidget(self.lan_btn, 5, 0)
        gl.addWidget(ui.PyFlameLabel(text="<i> Network Render Node</i>"), 5, 1, 1, 5)

        gl.addWidget(self.cloud_btn, 6, 0)
        gl.addWidget(ui.PyFlameLabel(text="<i>  Comfy Cloud (stills) + your Build (LTX video)</i>"), 6, 1, 1, 5)

        # ------------------------------------------------
        # Local Comfy
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text="Local Comfy", style=ui.Style.UNDERLINE), 7, 0, 1, 6)
        gl.addWidget(ui.PyFlameLabel(text="Comfy Root"), 8, 0)
        gl.addWidget(self.comfy_root_entry, 8, 1, 1, 4)
        gl.addWidget(comfy_browse_btn, 8, 5)
        gl.addWidget(ui.PyFlameLabel(text="Comfy Python"), 9, 0)
        gl.addWidget(self.comfy_py_entry, 9, 1, 1, 5)

        # ------------------------------------------------
        # LAN Setup
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text="LAN Setup", style=ui.Style.UNDERLINE), 10, 0, 1, 6)
        gl.addWidget(ui.PyFlameLabel(text="Server Address"), 11, 0)
        gl.addWidget(self.lan_host_entry, 11, 1, 1, 5)
        gl.addWidget(ui.PyFlameLabel(text="Server Port"), 12, 0)
        gl.addWidget(self.lan_port_entry, 12, 1, 1, 5)

        # ------------------------------------------------
        # Cloud Setup
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text="Cloud Setup", style=ui.Style.UNDERLINE), 13, 0, 1, 6)
        gl.addWidget(ui.PyFlameLabel(text="Cloud Server"), 14, 0)
        gl.addWidget(self.cloud_url_entry, 14, 1, 1, 5)
        gl.addWidget(key_show_btn, 15, 0)
        gl.addWidget(self.cloud_api_key_entry, 15, 1, 1, 5)
        gl.addWidget(ui.PyFlameLabel(text="Build Deployment"), 16, 0)
        gl.addWidget(self.cloud_deployment_entry, 16, 1, 1, 5)

        # ------------------------------------------------
        # Sounds
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text="Sounds", style=ui.Style.UNDERLINE), 17, 0, 1, 6)
        gl.addWidget(self.done_sound_btn, 18, 0)
        gl.addWidget(self.done_sound_entry, 18, 1, 1, 4)
        gl.addWidget(done_browse_btn, 18, 5)
        gl.addWidget(self.fail_sound_btn, 19, 0)
        gl.addWidget(self.fail_sound_entry, 19, 1, 1, 4)
        gl.addWidget(fail_browse_btn, 19, 5)
        gl.addWidget(ui.PyFlameLabel(text="<i> Button off = silent. Browse to pick your own .wav.</i>"), 20, 0, 1, 6)

        # ------------------------------------------------
        # Spacer
        # ------------------------------------------------

        gl.addWidget(ui.PyFlameLabel(text=""), 21, 0, 1, 6)

        # ------------------------------------------------
        # Buttons
        # ------------------------------------------------

        gl.addWidget(save_btn, 22, 4)
        gl.addWidget(cancel_btn, 22, 5)


#-------------------------------------
# Config
#-------------------------------------

# Build safe config values used before the user saves setup
# Returns expanded user paths and blank machine-specific values
def default_config():
    return {
        "work_root": DEFAULT_WORK_ROOT,
        "templates_dir": DEFAULT_TEMPLATES_DIR,
        "backend_mode": DEFAULT_BACKEND_MODE,
        "comfy_root": "",
        "comfy_py": "",
        "lan_host": "",
        "lan_port": DEFAULT_LAN_PORT,
        "cloud_url": DEFAULT_CLOUD_URL,
        "cloud_deployment_id": "",
        "cloud_api_key": "",
        "done_sound": DEFAULT_DONE_SOUND,
        "fail_sound": DEFAULT_FAIL_SOUND,
    }


# Normalize path-like config keys in place
# Consumes config dict; returns same dict for convenience
def normalize_config_paths(cfg):
    for key in ("work_root", "templates_dir", "comfy_root", "comfy_py", "done_sound", "fail_sound"):
        if cfg.get(key):
            cfg[key] = os.path.abspath(os.path.expanduser(str(cfg[key])))
    return cfg


# Load BCE config, returning defaults when missing
# Consumes config path; returns normalized config dict
def load_config():
    global _CONFIG_MISSING_WARNED

    os.makedirs(CONFIG_DIR, exist_ok=True)

    if not os.path.exists(CONFIG_PATH):
        if not _CONFIG_MISSING_WARNED:
            msg("No BCE config found. Run BCE > Setup and Config.", "warning", 8)
            _CONFIG_MISSING_WARNED = True
        return default_config()

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    defaults = default_config()
    for key, value in defaults.items():
        if not cfg.get(key):
            cfg[key] = value

    return normalize_config_paths(cfg)


# Persist BCE config in a stable order for easier reading
# Consumes config dict; writes config JSON
def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    cfg = dict(cfg)
    normalize_config_paths(cfg)

    ordered = {
        "work_root": cfg.get("work_root") or DEFAULT_WORK_ROOT,
        "templates_dir": cfg.get("templates_dir") or DEFAULT_TEMPLATES_DIR,
        "backend_mode": cfg.get("backend_mode") or DEFAULT_BACKEND_MODE,
        "comfy_root": cfg.get("comfy_root") or "",
        "comfy_py": cfg.get("comfy_py") or "",
        "lan_host": cfg.get("lan_host") or "",
        "lan_port": cfg.get("lan_port") or DEFAULT_LAN_PORT,
        "cloud_url": cfg.get("cloud_url") or DEFAULT_CLOUD_URL,
        "cloud_deployment_id": cfg.get("cloud_deployment_id") or "",
        "cloud_api_key": cfg.get("cloud_api_key") or "",
        "done_sound_on": cfg.get("done_sound_on", True),
        "done_sound": cfg.get("done_sound") or DEFAULT_DONE_SOUND,
        "fail_sound_on": cfg.get("fail_sound_on", True),
        "fail_sound": cfg.get("fail_sound") or DEFAULT_FAIL_SOUND,
    }

    text = json.dumps(ordered, indent=2)
    text = text.replace('  "backend_mode"', '\n  "backend_mode"')
    text = text.replace('  "comfy_root"', '\n  "comfy_root"')
    text = text.replace('  "lan_host"', '\n  "lan_host"')
    text = text.replace('  "cloud_url"', '\n  "cloud_url"')

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        f.write(text)
        f.write("\n")
    # It holds the API key in plain text: owner-only, like ~/.ssh files.
    os.chmod(CONFIG_PATH, 0o600)


# Ensure the BCE work root exists
# Consumes work root path; creates directory
def ensure_work_root(work_root):
    os.makedirs(work_root, exist_ok=True)


# Find a local Comfy from the folder the artist picked (the install folder or ComfyUI itself)
# Returns (comfy_root, comfy_py, note); either path is "" when not found
def find_local_comfy(folder):
    folder = os.path.abspath(os.path.expanduser(folder or ""))

    # Comfy Root is the folder with main.py: the one picked, or ComfyUI inside it.
    comfy_root = ""
    for path in (folder, os.path.join(folder, "ComfyUI")):
        if os.path.isfile(os.path.join(path, "main.py")):
            comfy_root = path
            break
    if not comfy_root:
        return "", "", f"No main.py in {folder} or {folder}/ComfyUI. Pick the folder ComfyUI is installed in."

    # Where people keep Comfy's Python, best first. A 'python' script beside ComfyUI is a wrapper
    # someone wrote on purpose (BCE Comfy's loads the NVIDIA driver first), so it wins.
    install = os.path.dirname(comfy_root)
    home = os.path.expanduser("~")
    candidates = [os.path.join(install, "python")]
    for base in (comfy_root, install):
        # Any venv, whatever it's called (venv, .venv, venv-linux): it has a pyvenv.cfg.
        candidates += [os.path.join(os.path.dirname(cfg), "bin", "python") for cfg in sorted(glob.glob(os.path.join(base, "*", "pyvenv.cfg")))]
    for base in (install, home):
        for conda in ("miniconda3", "anaconda3", "miniforge3"):
            candidates += sorted(glob.glob(os.path.join(base, conda, "envs", "*", "bin", "python")))

    # A folder name proves nothing: the right Python is the one that can import torch.
    for py in candidates:
        if not os.access(py, os.X_OK):
            continue
        try:
            ok = subprocess.run([py, "-c", "import torch"], capture_output=True, timeout=60).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        if ok:
            return comfy_root, py, f"Found Comfy: {comfy_root}\nPython: {py}"

    return comfy_root, "", f"Found Comfy: {comfy_root}\nNo Python with torch found near it. Set Comfy Python by hand (install.md)."


# Sum up the job folders for the purge dialog, so an artist sees what's clogging the disk
# Consumes jobs root path; returns size, job count and oldest date as one line of text
def job_folder_summary(work_root):
    size = 0
    job_ids = []
    for folder, dirs, files in os.walk(work_root):
        job_ids += [d for d in dirs if re.fullmatch(r"\d{8}_\d{6}", d)]
        for name in files:
            # A running job can rename or remove a temp file while we walk. Setup still has to open.
            try:
                size += os.lstat(os.path.join(folder, name)).st_size
            except FileNotFoundError:
                pass

    if not job_ids:
        return "No jobs on disk"

    # The job id is its start time, which survives copies and touches that a file date doesn't.
    oldest = datetime.datetime.strptime(min(job_ids), "%Y%m%d_%H%M%S")
    jobs = "1 job" if len(job_ids) == 1 else f"{len(job_ids)} jobs"
    return f"{size / 1024**3:.1f} GB - {jobs}, going back to {oldest:%b} {oldest.day}, {oldest.year}"


# Remove existing job folders below a jobs root
# Consumes jobs root path; deletes direct child directories and returns how many jobs went with them
def purge_jobs(jobs_root):
    # The direct children are the category folders, so count the job folders inside them first.
    removed = 0
    for folder, dirs, files in os.walk(jobs_root):
        removed += len([d for d in dirs if re.fullmatch(r"\d{8}_\d{6}", d)])

    if os.path.isdir(jobs_root):
        for name in os.listdir(jobs_root):
            path = os.path.join(jobs_root, name)
            if os.path.isdir(path):
                subprocess.run(["/bin/rm", "-rf", path], check=False)

    os.makedirs(jobs_root, exist_ok=True)
    return removed


#-------------------------------------
# Job / Manifest
#-------------------------------------

# Create timestamp-based job identifiers
# Returns full and short IDs used in paths/node names
def now_job_ids():
    now = datetime.datetime.now()
    job_id       = now.strftime("%Y%m%d_%H%M%S")
    # Seconds in the short id too: two launches in one minute gave two Write nodes the same
    # name, Flame renamed the second (_1) and its source .clip landed under the wrong name.
    job_id_short = now.strftime("%H%M%S_%m%d")
    return job_id, job_id_short


# One job name for the compass and the Cancel window, so the artist can match them by eye:
# "BCE_CleanPlate305" + 20261108_154455 -> "CleanPlate305_154455". "BCE" is dropped (the node
# beside it already says so); the launch time to the second keeps two jobs from one node apart.
# Underscores only: Flame turns spaces and colons in a node name into "_".
def job_label(node_name, job_id):
    name = node_name[3:].lstrip("_ ") if node_name.startswith("BCE") else node_name
    return f"{name}_{job_id[9:15]}".lstrip("_")


# Build a new job folder structure and job metadata dict
# Consumes config, source node, selection; creates job directories
def new_job(cfg, node, selection):
    work_root = cfg.get("work_root", DEFAULT_WORK_ROOT)
    job_id, job_id_short = now_job_ids()

    job_dir = os.path.join(work_root, job_id)

    mbox_dir      = os.path.join(job_dir, "mbox")
    comfy_dir     = os.path.join(job_dir, "comfy")
    comfy_out_dir = os.path.join(job_dir, "comfy_out")

    os.makedirs(mbox_dir, exist_ok=True)
    os.makedirs(comfy_dir, exist_ok=True)
    os.makedirs(comfy_out_dir, exist_ok=True)

    mbox_setup_path = os.path.join(mbox_dir, "mbox_setup.matchbox_node")

    return {
        "cfg": cfg,
        "node": node,
        "selection": selection,

        "work_root": work_root,
        "job_id": job_id,
        "job_id_short": job_id_short,

        "job_dir": job_dir,
        "mbox_dir": mbox_dir,
        "comfy_dir": comfy_dir,
        "comfy_out_dir": comfy_out_dir,

        "mbox_setup_path": mbox_setup_path,
        "manifest_path": os.path.join(job_dir, "manifest.json"),
    }


# Create the initial manifest for a prepared job
# Consumes job metadata; returns manifest dict
def new_manifest(job):
    node = job["node"]
    return {
        "job_id": job["job_id"],
        "job_id_short": job["job_id_short"],
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "status": "prepare_started",

        "node": str(node.name).strip("'\""),

        "seed": None,
        "template": None,
        "settings": None,
        "files": None,
        "geometry": None,
        "comfy_api": None,
    }


# Read a saved job manifest
# Consumes manifest path; returns manifest dict
def load_manifest(manifest_path):
    with open(manifest_path, "r", encoding="utf-8") as f:
        return json.load(f)


# Write current manifest state to disk
# Consumes manifest path and dict; writes JSON
def save_manifest(manifest_path, manifest):
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str)


#-------------------------------------
# Selection / Node helpers
#-------------------------------------


# Resolve a selected Batch node back to its BCE job folder
# Consumes selection; returns job_id, job_dir, node or Nones
def get_job_id(selection, quiet=False):
    node = None
    for item in (selection or []):
        if isinstance(item, flame.PyNode):
            node = item
            break

    if not node:
        if not quiet:
            msg("no node selected", "warning", 6)
        return None, None, None

    media_path = str(node.media_path).strip("'\"")
    p = PurePosixPath(media_path)

    parts = p.parts
    if "bce_jobs" not in parts:
        if not quiet:
            msg("Could not find BCE job folder", "warning", 6)
        return None, None, None

    i = parts.index("bce_jobs")
    job_index = None
    for idx in range(i + 1, len(parts)):
        name = parts[idx]
        if len(name) == 15 and name[8] == "_" and name.replace("_", "").isdigit():
            job_index = idx
            break

    if job_index is None:
        if not quiet:
            msg("Could not find BCE job id", "warning", 6)
        return None, None, None

    job_id = parts[job_index]

    job_dir = str(PurePosixPath(*parts[:job_index + 1]))

    return job_id, job_dir, node


# Render only the selected Write node while preserving bypass states
# Consumes Write node; mutates temporary bypass states and triggers Flame render
def render_write_node(node):
    nodes_bypass = []
    for n in flame.batch.nodes:
        if isinstance(n, (flame.PyRenderNode, flame.PyWriteFileNode)):
            nodes_bypass.append((n, n.bypass.get_value()))

    try:
        for n, _state in nodes_bypass:
            if n == node:
                n.bypass.set_value(False)
            else:
                n.bypass.set_value(True)

        dbg("rendering source Write node")
        flame.execute_shortcut("Render (Current Mode)")

    finally:
        for n, state in nodes_bypass:
            n.bypass.set_value(state)


# Return the BCE Matchbox node matching shader_name from the Flame selection
# Consumes Flame selection and shader name; returns PyNode or None
# The BCE node's prompt is its Note, from the saved Matchbox setup XML.
# Flame 2027 wraps it in CDATA (<Note><![CDATA[man, gun]]></Note>); plain text is XML-escaped.
# Consumes setup XML text; returns the prompt string
def read_note(xml):
    m = re.search(r"<Note>(.*?)</Note>", xml, re.DOTALL)
    if not m:
        return ""
    text = m.group(1).strip()
    cdata = re.fullmatch(r"<!\[CDATA\[(.*)\]\]>", text, re.DOTALL)
    return cdata.group(1).strip() if cdata else html.unescape(text)


def find_matchbox_node(selection, shader_name):
    for obj in (selection or []):
        if not isinstance(obj, flame.PyNode):
            continue
        if obj.type != "Matchbox":
            continue
        if obj.shader_name == shader_name:
            return obj
    return None


def _transport_movie_path(job_dir, manifest):
    files = manifest.get("files") or {}
    result_name_base = files.get("result")
    transport_movie = files.get("transport_movie") or f"{result_name_base}_transport.mp4"
    source_video_dir = os.path.join(job_dir, "source_video")
    os.makedirs(source_video_dir, exist_ok=True)
    return os.path.join(source_video_dir, transport_movie)


def _transport_is_current(transport_path, source_dir):
    if not os.path.isfile(transport_path):
        return False

    tifs = [
        name for name in os.listdir(source_dir)
        if name.lower().endswith(".tif")
    ]
    if not tifs:
        return True

    transport_mtime = os.path.getmtime(transport_path)

    for name in tifs:
        path = os.path.join(source_dir, name)
        if os.path.isfile(path) and os.path.getmtime(path) > transport_mtime:
            return False

    return True


# Build the ffmpeg transport movie from the TIFF source sequence
# Consumes job_dir, manifest, fps; returns transport movie path
def build_transport_movie(job_dir, manifest, fps, fps_arg=None):
    source_dir = os.path.join(job_dir, "source_frame")
    transport_path = _transport_movie_path(job_dir, manifest)
    files = manifest.get("files") or {}
    source_name_base = files.get("source")
    pattern = os.path.join(source_dir, f"{source_name_base}.%04d.tif")

    if _transport_is_current(transport_path, source_dir):
        dbg(f"SAM transport movie exists: {transport_path}")
        return transport_path

    if not os.path.isdir(source_dir):
        raise RuntimeError(f"source_frame dir missing: {source_dir}")

    tifs = [name for name in os.listdir(source_dir) if name.lower().endswith(".tif")]
    if not tifs:
        raise RuntimeError(f"source TIFF sequence not found: {source_dir}")

    # Flame numbers the TIFFs by Batch frame (a range can start past frame 1); ffmpeg only looks
    # for a first frame between 0 and 4 unless told where to start.
    first = min(int(m.group(1)) for name in tifs if (m := re.search(r"\.(\d+)\.tif$", name, re.IGNORECASE)))

    cmd = [
        "ffmpeg",
        "-y",
        "-framerate", str(fps_arg or float(fps)),
        "-start_number", str(first),
        "-i", pattern,
        "-c:v", "libx264",
        # Fine detail needs this: at crf 18 4:2:0 SAM lost a thin rope. About 3x the size, still small.
        "-crf", "8",
        "-pix_fmt", "yuv444p",
        "-movflags", "+faststart",
        transport_path,
    ]

    msg("building SAM transport movie...", "info", 6)
    dbg(" ".join(cmd))

    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )

    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + (p.stderr or ""))

    if not os.path.isfile(transport_path):
        raise RuntimeError(f"SAM transport movie was not created: {transport_path}")

    deleted = 0
    for name in os.listdir(source_dir):
        if name.lower().endswith(".tif"):
            os.remove(os.path.join(source_dir, name))
            deleted += 1

    dbg(f"deleted {deleted} SAM source TIFF frame(s)")

    dbg(f"SAM transport ready: {transport_path}")
    return transport_path


#-------------------------------------
# Job file checks
#-------------------------------------

# Validate required manifest and API files for launch/import
# Consumes job dir; returns manifest path and API JSON path or Nones
def check_files(job_dir):
    manifest_path = os.path.join(job_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        flame.messages.show_in_dialog(
            title="BCE",
            message="This job's folder is gone or incomplete (purged or deleted?).\n\n"
                    "manifest.json not found.\n\n"
                    "Run Launch AI Workflow on the BCE node to start a new job.",
            type="error",
            buttons=["Close"],
        )
        return None, None

    comfy_dir = os.path.join(job_dir, "comfy")
    if not os.path.isdir(comfy_dir):
        flame.messages.show_in_dialog(
            title="BCE",
            message="This job's folder is gone or incomplete (purged or deleted?).\n\n"
                    "comfy/ folder not found.\n\n"
                    "Run Launch AI Workflow on the BCE node to start a new job.",
            type="error",
            buttons=["Close"],
        )
        return None, None

    api_json = None
    for fname in os.listdir(comfy_dir):
        if fname.endswith("_API.json"):
            api_json = os.path.join(comfy_dir, fname)
            break

    if not api_json:
        flame.messages.show_in_dialog(
            title="BCE",
            message="This job's folder is gone or incomplete (purged or deleted?).\n\n"
                    "No *_API.json found in comfy/.\n\n"
                    "Run Launch AI Workflow on the BCE node to start a new job.",
            type="error",
            buttons=["Close"],
        )
        return None, None

    return manifest_path, api_json


#-------------------------------------
# Prepare helpers
#-------------------------------------

# Resolve the Write File export template for the active backend mode
# Consumes config and mode; returns template setup path
def get_export_template_path(cfg, backend_mode="local"):
    templates_dir = cfg.get("templates_dir", TEMPLATES_DIR)

    if backend_mode == "cloud":
        return os.path.join(templates_dir, "write_nodes", "bce_wf_tiff")

    return os.path.join(templates_dir, "write_nodes", "bce_wf_exr")


# Resolve the source-frame file extension for the active backend mode
# Consumes mode; returns extension without leading dot
def get_source_ext_for_backend(backend_mode="local"):
    if backend_mode == "cloud":
        return "tif"

    return "exr"


# Patch the saved Matchbox setup with the resolved seed value
# Consumes Matchbox setup path and seed; mutates the setup XML file
def patch_mbox_seed_value(mbox_setup_path, seed_value):
    with open(mbox_setup_path, "r", encoding="utf-8") as f:
        xml = f.read()

    m = re.search(r'(<Channel Name="Seed">.*?</Channel>)', xml, re.DOTALL)
    if not m:
        raise RuntimeError("Seed channel not found in Matchbox setup")

    block = m.group(1)

    if re.search(r"<Value>.*?</Value>", block, re.DOTALL):
        block_new = re.sub(
            r"<Value>.*?</Value>",
            f"<Value>{int(seed_value)}</Value>",
            block,
            count=1,
            flags=re.DOTALL,
        )
    else:
        if "</Channel>" not in block:
            raise RuntimeError("Malformed Seed channel in Matchbox setup")

        block_new = block.replace(
            "</Channel>",
            f"<Value>{int(seed_value)}</Value></Channel>",
            1,
        )

    xml = xml[:m.start()] + block_new + xml[m.end():]

    with open(mbox_setup_path, "w", encoding="utf-8") as f:
        f.write(xml)


# Patch a Write File export-node setup for this job's source-frame output
# Consumes template path, destination path, output path/name/frame; writes XML
def patch_export_node(src_export_node_path, dst_export_node_path, file_path, name_pattern, current_time):
    with open(src_export_node_path, "r", encoding="utf-8") as f:
        xml = f.read()

    frame = int(current_time)

    xml = re.sub(r"<FilePath>.*?</FilePath>", f"<FilePath>{file_path}</FilePath>", xml, count=1, flags=re.DOTALL)
    xml = re.sub(r"<NamePattern>.*?</NamePattern>", f"<NamePattern>{name_pattern}</NamePattern>", xml, count=1, flags=re.DOTALL)
    xml = re.sub(r"<Current_Time>.*?</Current_Time>", f"<Current_Time>{frame}</Current_Time>", xml, count=1, flags=re.DOTALL)

    with open(dst_export_node_path, "w", encoding="utf-8") as f:
        f.write(xml)


# Prepare source-frame export metadata before creating the Batch branch
# Consumes node callbacks and job paths; writes patched export setup and returns prep dict
def prepare_write_export(
    selection,
    cfg,
    job_dir,
    job_id_short,
    mbox_setup_path,
    render_mode,
    mbox_reader,
    source_finder,
    source_name_base=None,
    export_template_name=None,
):
    src = source_finder(selection)
    if not src:
        return None
    if not source_name_base:
        raise RuntimeError("missing source_name_base")

    if export_template_name:
        template_path = os.path.join(
            cfg.get("templates_dir", TEMPLATES_DIR),
            "write_nodes",
            export_template_name,
        )
    else:
        template_path = get_export_template_path(cfg, render_mode)

    out_dir = os.path.join(job_dir, "source_frame")
    os.makedirs(out_dir, exist_ok=True)

    probe = mbox_reader(mbox_setup_path)
    cur = probe["current_time"]

    patched_template_path = os.path.join(os.path.dirname(mbox_setup_path), "write_patched.export_node")
    name_pattern = f"{source_name_base}."

    patch_export_node(
        template_path,
        patched_template_path,
        out_dir + "/",
        name_pattern,
        cur,
    )

    return {
        "src": src,
        "frame": cur,
        "out_dir": out_dir,
        "probe": probe,
        "patched_template_path": patched_template_path,
        "source_name_base": source_name_base,
    }


# Build the frozen source-frame branch used by launch
# Consumes prep/job naming info; creates Mux, Write File, and Compass nodes
def add_write_branch(
    prep,
    job_id,
    job_id_short,
    mux_name_base="Node_on_frame",
    write_name_base="node_src",
    source_has_matte=False,
    freeze_current_frame=True,
    include_frame_in_mux_name=True,
    compass_name=None,
):
    src = prep["src"]
    frame = prep["frame"]
    patched_template_path = prep["patched_template_path"]

    existing = [str(n.name)[1:-1] for n in flame.batch.nodes]

    # Compass name, worked out first so earlier jobs from this node can be counted (see below).
    # The node's own name is the artist's, so it's left alone; a renamed node keeps its name.
    label = compass_name or job_label(str(src.name).strip("'\""), job_id)
    node_label = label.rsplit("_", 1)[0]

    # A relaunch with the last job's branch still in Batch would land right on top of it:
    # step each new branch down by one branch height per earlier compass from this node.
    earlier_jobs = sum(1 for name in existing if name.startswith(node_label + "_"))
    branch_drop = 250 * earlier_jobs

    mux = flame.batch.create_node("Mux")

    flame.batch.connect_nodes(src, "Default", mux, "Input_0")

    if source_has_matte:
        flame.batch.connect_nodes(src, "OutMatte", mux, "Matte_0")

    if freeze_current_frame:
        mux.range_active.set_value(True)
        mux.range_start.set_value(int(frame))
        mux.range_end.set_value(int(frame))
    else:
        mux.range_active.set_value(False)

    mux_name = mux_name_base
    if include_frame_in_mux_name:
        mux_name = f"{mux_name_base}_{frame}"

    mux.name = make_unique_name(existing, mux_name)
    existing.append(str(mux.name)[1:-1])

    mux.pos_x.set_value(src.pos_x.get_value() + 150)
    mux.pos_y.set_value(src.pos_y.get_value() - branch_drop)

    mux.before_range = "Repeat First"
    mux.after_range = "Repeat Last"

    write_node = flame.batch.create_node("Write File")
    write_node.load_node_setup(patched_template_path)

    # Flame resets EXR compression to RLE when it loads a Write node setup (2023, and
    # 2024.1 confirmed: bce_wf_exr says PIZ, the frames came out RLE). Set it by name instead.
    if write_node.file_type.get_value() == "OpenEXR":
        write_node.compress = True
        write_node.compress_mode = "PIZ"

    flame.batch.connect_nodes(mux, "Default", write_node, "Default")

    if source_has_matte:
        flame.batch.connect_nodes(mux, "OutMatte", write_node, "Matte")

    write_node.pos_x.set_value(mux.pos_x.get_value() + 250)
    write_node.pos_y.set_value(mux.pos_y.get_value() + 20)

    write_node.name = make_unique_name(existing, write_name_base)
    existing.append(str(write_node.name)[1:-1])

    comp = flame.batch.encompass_nodes([write_node])
    if not comp:
        return {"mux": mux, "write": write_node, "compass": None}

    # Named after the BCE node so a Batch full of jobs reads by node; find_compass_for_job finds
    # it again by the launch time in the name (artists may add text around it).
    comp.name = label
    comp.colour = BCE_COLOR_PREP
    comp.width += 100
    comp.pos_x -= 50
    comp.height += 125
    comp.pos_y -= 150

    return {"mux": mux, "write": write_node, "compass": comp}


# Save current node setup as a Matchbox setup snapshot for this job
# Consumes job paths/node; writes setup file and mutates manifest status
def save_mbox_setup(job, manifest):
    p = job["mbox_setup_path"]
    dbg(f"Matchbox setup snapshot: {p}")
    job["node"].save_node_setup(p)
    manifest["status"] = "mbox_setup_saved"


# Return the Comfy API graph from either bare or wrapped API JSON
# Consumes loaded JSON; returns graph dict or raises for GUI/invalid templates
def api_graph_from_template(data):
    if not isinstance(data, dict):
        raise RuntimeError("Selected template is not a valid Comfy API JSON object.")

    if isinstance(data.get("nodes"), list):
        raise RuntimeError(
            "Selected template appears to be a Comfy GUI workflow, not API JSON. Use an API JSON template."
        )

    if isinstance(data.get("prompt"), dict):
        return data["prompt"]

    return data


# Iterate node-like API entries while safely skipping unrelated values
# Consumes API graph dict; yields (node_id, node) entries with class_type and/or inputs
def iter_api_items(graph):
    if not isinstance(graph, dict):
        raise RuntimeError("Selected template API graph is not a valid JSON object.")

    for node_id, node in graph.items():
        if not isinstance(node, dict):
            continue
        if "class_type" not in node and "inputs" not in node:
            continue
        yield str(node_id), node


# Iterate node-like API entries while safely skipping unrelated values
# Consumes API graph dict; yields node dicts with class_type and/or inputs
def iter_api_nodes(graph):
    for _node_id, node in iter_api_items(graph):
        yield node


# Record created Batch branch paths/nodes for later launch and manifest lookup
# Consumes shared prep info and created nodes; mutates job and manifest
def record_write_branch(job, manifest, prep, nodes):
    job["branch_info"] = {
        "template_used": prep["patched_template_path"],
        "out_dir": prep["out_dir"],
        "probe": prep["probe"],
        "write_node": nodes["write"],
        "mux_node": nodes["mux"],
        "compass_node": nodes["compass"],
    }
    job["probe"] = prep["probe"]

    manifest["settings"] = prep["probe"]
    manifest["status"] = "write_node_created"


# Find a tagged node in a Comfy API graph
# Consumes API dict and tag/class filter; returns (node_id, node) or (None, None)
def find_api_node_by_tag(wf, tag, class_type=None):
    for nid, node in (wf or {}).items():
        title = ((node.get("_meta") or {}).get("title") or "")
        if tag in title and (class_type is None or node.get("class_type") == class_type):
            return nid, node
    return None, None


# Mutate a tagged [BCE:LOAD] node in place for cloud mode.
# Consumes API node/image name; returns the same node with LoadImage inputs.
def mutate_load_node_for_cloud(node, image_name):
    meta = node.get("_meta")

    node["class_type"] = "LoadImage"
    node["inputs"] = {
        "image": image_name,
    }

    if meta is not None:
        node["_meta"] = meta

    title = ((node.get("_meta") or {}).get("title") or "")
    if "[BCE:LOAD]" not in title:
        node.setdefault("_meta", {})["title"] = "Load Image [BCE:LOAD]"

    return node


#-------------------------------------
# Image and result-size helpers
#-------------------------------------

# Read dimensions from supported image headers without loading pixels
# Consumes PNG/TIFF/EXR path; returns (width, height) or (None, None)
def read_image_size(path):
    p = path.lower()

    if p.endswith(".png"):
        with open(path, "rb") as f:
            if f.read(8) != b"\x89PNG\r\n\x1a\n":
                return None, None
            f.seek(16)
            w = struct.unpack(">I", f.read(4))[0]
            h = struct.unpack(">I", f.read(4))[0]
        return w, h

    if p.endswith(".tif") or p.endswith(".tiff"):
        with open(path, "rb") as f:
            header = f.read(8)
            if len(header) != 8:
                return None, None

            byte_order = header[:2]
            if byte_order == b"II":
                endian = "<"
            elif byte_order == b"MM":
                endian = ">"
            else:
                return None, None

            if struct.unpack(endian + "H", header[2:4])[0] != 42:
                return None, None

            ifd_offset = struct.unpack(endian + "I", header[4:8])[0]
            f.seek(ifd_offset)
            raw_count = f.read(2)
            if len(raw_count) != 2:
                return None, None

            count = struct.unpack(endian + "H", raw_count)[0]
            width = None
            height = None

            for _i in range(count):
                entry = f.read(12)
                if len(entry) != 12:
                    return None, None

                tag, field_type, value_count, value_offset = struct.unpack(endian + "HHII", entry)
                if tag not in (256, 257) or value_count < 1:
                    continue

                value = None
                if field_type == 3:
                    if endian == "<":
                        value = value_offset & 0xFFFF
                    else:
                        value = value_offset >> 16
                elif field_type == 4:
                    value = value_offset

                if tag == 256:
                    width = value
                elif tag == 257:
                    height = value

            if width and height:
                return int(width), int(height)

        return None, None

    if p.endswith(".exr"):
        with open(path, "rb") as f:
            if f.read(4) != b"\x76\x2f\x31\x01":
                return None, None

            f.seek(8)

            display_w = display_h = None
            data_w = data_h = None

            while True:
                name = bytearray()
                while True:
                    c = f.read(1)
                    if not c:
                        return None, None
                    if c == b"\x00":
                        break
                    name.extend(c)

                if not name:
                    break

                atype = bytearray()
                while True:
                    c = f.read(1)
                    if not c:
                        return None, None
                    if c == b"\x00":
                        break
                    atype.extend(c)

                size_bytes = f.read(4)
                if len(size_bytes) != 4:
                    return None, None
                size = struct.unpack("<I", size_bytes)[0]
                value = f.read(size)
                if len(value) != size:
                    return None, None

                if bytes(name) in (b"displayWindow", b"dataWindow"):
                    if size != 16:
                        continue
                    xmin, ymin, xmax, ymax = struct.unpack("<4i", value)
                    w = xmax - xmin + 1
                    h = ymax - ymin + 1

                    if bytes(name) == b"displayWindow":
                        display_w, display_h = w, h
                    else:
                        data_w, data_h = w, h

            if display_w and display_h:
                return display_w, display_h
            if data_w and data_h:
                return data_w, data_h

    return None, None


# Determine source/output extensions from tagged API load/save nodes
# Consumes Comfy API JSON path; returns source and output extensions
def read_api_io_exts(api_json):
    src_ext = "exr"
    out_ext = "png"

    try:
        with open(api_json, "r", encoding="utf-8") as f:
            wf = json.load(f)

        _nid, n_load = find_api_node_by_tag(wf, "[BCE:LOAD]")
        if n_load:
            load_type = str(n_load.get("class_type") or "")
            if load_type == "LoadEXR":
                src_ext = "exr"
            elif "RadianceDigitalCinemaRead" in load_type or load_type == "BCELoadFrames":
                src_ext = "exr"
            elif load_type == "LoadImage":
                src_ext = "tif"

        _nid, n_save = find_api_node_by_tag(wf, "[BCE:SAVE]")
        if n_save:
            save_type = str(n_save.get("class_type") or "")
            if save_type == "SaveEXR":
                out_ext = "exr"
            elif "RadianceDigitalCinemaWrite" in save_type:
                out_ext = "exr"
            elif save_type == "SaveImage":
                out_ext = "png"
            elif save_type == "SaveImageAdvanced":
                out_ext = (n_save.get("inputs") or {}).get("format") or "png"

    except Exception:
        pass

    return src_ext, out_ext


# Build the shared result-size payload used by launch/import helpers
# Consumes dimensions and offsets; returns normalized result_size dict
def build_result_size(src_w, src_h, out_w, out_h, x_offset=0.0, y_offset=0.0):
    src_w = int(src_w)
    src_h = int(src_h)
    out_w = int(out_w)
    out_h = int(out_h)

    src_mp = (src_w * src_h) / 1_000_000.0
    out_mp = (out_w * out_h) / 1_000_000.0

    return {
        "src_w": src_w,
        "src_h": src_h,
        "out_w": out_w,
        "out_h": out_h,
        "x_offset": float(x_offset),
        "y_offset": float(y_offset),
        "mp_delta": float(out_mp - src_mp),
        "same_size": (src_w == out_w and src_h == out_h),
    }


# Read the size of the rendered source frame on disk
# Consumes job dir, manifest, and API JSON; returns (width, height)
def source_plate_size(job_dir, manifest, api_json):
    files = manifest.get("files") or {}
    source_name_base = files.get("source")
    if not source_name_base:
        raise RuntimeError("missing files.source")

    src_ext = files.get("source_ext")
    if not src_ext:
        comfy_api = manifest.get("comfy_api") or {}
        comfy_source_media = str(comfy_api.get("comfy_source_media") or "")
        _root, ext = os.path.splitext(comfy_source_media)
        src_ext = ext.lstrip(".")
    if not src_ext:
        src_ext, _out_ext = read_api_io_exts(api_json)
    src_plate = os.path.join(
        job_dir,
        "source_frame",
        f"{source_name_base}.0001.{src_ext}",
    )
    # Whole-clip jobs write the Batch range, which may not start at frame 1.
    if not os.path.exists(src_plate):
        frames = sorted(glob.glob(os.path.join(job_dir, "source_frame", f"{source_name_base}.*.{src_ext}")))
        if frames:
            src_plate = frames[0]

    src_w, src_h = read_image_size(src_plate)
    if not (src_w and src_h):
        raise RuntimeError(f"could not read source size: {src_plate}")
    return int(src_w), int(src_h)


# Compute result sizing from manifest geometry and the source size.
# Before the source render the size comes from the Matchbox setup; after it, from the EXR on disk.
# Consumes manifest and source width/height; returns result_size dict
def compute_result_size(manifest, src_w, src_h):
    policy = manifest.get("geometry") or {"mode": "same_as_source"}
    mode = str(policy.get("mode") or "same_as_source")

    if mode == "same_as_source":
        out_w = int(src_w)
        out_h = int(src_h)
        x_offset = 0.0
        y_offset = 0.0

    elif mode == "source_plus_padding":
        left = int(policy.get("left") or 0)
        right = int(policy.get("right") or 0)
        top = int(policy.get("top") or 0)
        bottom = int(policy.get("bottom") or 0)

        out_w = int(src_w) + left + right
        out_h = int(src_h) + top + bottom
        x_offset = (left - right) / 2.0
        y_offset = (bottom - top) / 2.0

    elif mode == "source_scale":
        scale_x = float(policy.get("scale_x") or 1.0)
        scale_y = float(policy.get("scale_y") or 1.0)

        out_w = int(round(int(src_w) * scale_x))
        out_h = int(round(int(src_h) * scale_y))
        x_offset = 0.0
        y_offset = 0.0

    elif mode == "explicit_size":
        out_w = int(policy.get("out_w") or 0)
        out_h = int(policy.get("out_h") or 0)
        x_offset = float(policy.get("x_offset") or 0.0)
        y_offset = float(policy.get("y_offset") or 0.0)

        if not (out_w and out_h):
            raise RuntimeError("explicit_size result_policy missing out_w/out_h")

    else:
        raise RuntimeError(f"unknown result_policy mode: {mode}")

    result_size = build_result_size(src_w, src_h, out_w, out_h, x_offset, y_offset)
    result_size["show_axis_offset"] = bool(policy.get("show_axis_offset", False))

    return result_size


# Show the launch confirmation, with result-size context when available
# Consumes optional result_size, node label, backend mode; returns selected dialog button
def launch_dialog(result_size=None, node_name="BCE", mode="local", lines=None, build=False):
    # Say where the job is about to render: the machine for local/LAN, which cloud otherwise.
    # Light on the word "Comfy": it scares artists.
    # On cloud, whole-clip (LTX) jobs go to our Build deployment, stills to stock Comfy Cloud
    # (same rule as the runner: manifest has a "clip" block).
    # Name the target, so it's clear which of the two clouds (and bills) this job uses.
    cfg = load_config()
    if mode == "cloud" and build:
        # First deployment in the list; the runner falls back to the next one only if no GPU is free.
        first = str(cfg.get("cloud_deployment_id") or "").split(",")[0].strip()
        # Short id, as the Deploy page shows it (dep-1a2b3c4d); the full URL is in the runner log.
        backend = f"Cloud: your Build ({first.split('//')[-1].split('.')[0][:12]})"
    elif mode == "cloud":
        backend = f"Cloud: {str(cfg.get('cloud_url') or DEFAULT_CLOUD_URL).split('//')[-1].rstrip('/')}"
    elif mode == "lan":
        backend = f"{str(cfg.get('lan_host', '')).strip()} (LAN)"
    else:
        backend = f"{socket.gethostname().split('.')[0]} (local)"

    # Orange bold for what needs a second look: WARNING lines, and an Outpaint that adds nothing
    orange = '<span style="color: rgb(240, 160, 32); font-weight: bold;">{}</span>'

    message = ""
    if result_size is not None:
        if result_size.get("same_size"):
            message += orange.format("RESULT SIZE UNCHANGED!") + "\n\n"
        else:
            message += f"ADDING {float(result_size.get('mp_delta', 0.0)):+.2f} MegaPixels\n\n"

        src_w = int(result_size.get("src_w") or 0)
        src_h = int(result_size.get("src_h") or 0)
        out_w = int(result_size.get("out_w") or 0)
        out_h = int(result_size.get("out_h") or 0)
        message += html.escape(f"{node_name}: {src_w}×{src_h}  →  {out_w}×{out_h}") + "\n\n"
    else:
        message += html.escape(f"BCE {node_name}") + "\n\n"

    # Category lines (frames, model padding, warnings) from the node's prepare
    for line in lines or []:
        if "WARNING" in line:
            message += orange.format(html.escape(line)) + "\n"
        else:
            message += html.escape(line) + "\n"
    if lines:
        message += "\n"

    message += f"Rendering on {html.escape(backend)}\n\n\nProceed?"

    # Our own small Qt dialog, not flame.messages.show_in_dialog: Flame's dialog is plain text
    # only (tested 2027), so it can't colour the warnings. Returns "Launch" or "Cancel" the same way.
    # Enter = Launch (artists slam Enter); Esc or closing the window = Cancel.
    pressed = {"button": "Cancel"}
    window = ui.QtWidgets.QDialog()
    window.setWindowTitle("BCE Launch")
    window.setWindowFlags(window.windowFlags() | ui.QtCore.Qt.WindowStaysOnTopHint)
    window.setStyleSheet("QDialog { background-color: rgb(36, 36, 36); }")

    def press(button):
        pressed["button"] = button
        window.close()

    # white-space: pre keeps the line breaks.
    # Rich text ignores the window's font, so name it here too.
    text = ui.QtWidgets.QLabel(f'<div style="white-space: pre; font-family: {ui.PYFLAME_FONT};">{message}</div>')
    text.setStyleSheet(f"color: {ui.Color.TEXT_BRIGHT.value};")

    cancel_btn = ui.PyFlameButton(text="Cancel", connect=lambda: press("Cancel"), width=110, max_width=False)
    launch_btn = ui.PyFlameButton(text="Launch", connect=lambda: press("Launch"), width=110, max_width=False, color=ui.Color.BLUE)
    cancel_btn.setAutoDefault(False)
    launch_btn.setDefault(True)

    buttons = ui.QtWidgets.QHBoxLayout()
    buttons.addStretch()
    buttons.addWidget(cancel_btn)
    buttons.addWidget(launch_btn)

    layout = ui.QtWidgets.QVBoxLayout(window)
    layout.setContentsMargins(24, 20, 24, 16)
    layout.addWidget(text)
    layout.addSpacing(10)
    layout.addLayout(buttons)

    window.exec()

    return pressed["button"]


# Launch dialog lines for a whole-clip (video) node: frame range, 8n+1 padding, model size, limits.
# The LTX numbers are passed in by the category file; SAM passes none and gets the frames line only.
# frames_limit_from: "model's" when the card sets the limit, "tested" when it's only as far as we've gone.
# Over a limit is a WARNING line, never a refusal: the artist may want to try.
# Consumes manifest clip dict and where the range came from; returns list of lines
def clip_dialog_lines(clip, range_from, size_multiple=0, max_w=0, max_h=0, max_frames=0, frames_limit_from="model's"):
    w, h = int(clip["width"]), int(clip["height"])
    start, frames, sent = int(clip["start"]), int(clip["frames"]), int(clip["frames_sent"])

    lines = [f"Range {start}-{start + frames - 1} ({frames}) from the {range_from}"]

    # LTX works in blocks of 8 frames plus 1 to start ('8n+1'); the Usage window explains it.
    blocks = (sent - 1) // 8
    if sent != frames:
        lines.append(f"Frames {blocks} blocks ({sent}), {sent - frames} tails added, dropped on import")
    elif max_frames:
        lines.append(f"Frames {blocks} blocks ({sent}), no tails added")

    if size_multiple:
        m = size_multiple
        pw, ph = w + (-w % m), h + (-h % m)
        if (pw, ph) != (w, h):
            lines.append(f"Size {w}×{h} padded to {pw}×{ph} (÷{m}), cropped back")
        else:
            lines.append(f"Size {w}×{h} (÷{m}), no padding")

    # One WARNING line per limit, then one generic line: the artist knows what they sent.
    over = []
    if max_w and (w > max_w or h > max_h):
        over.append(f"WARNING: {w}×{h} is over the model's {max_w}×{max_h}.")
    if max_frames and frames > max_frames:
        over.append(f"WARNING: {frames} frames is over the {frames_limit_from} {max_frames}.")
    if over:
        lines.append("\n" + "\n".join(over) + "\nThe farther past the model's limits, the more unpredictable the results.\n"
                     "\nConsider splitting and/or cropping for better results.")

    return lines


# Turn a usage file (docs/usage/<shader>.md) into the Usage window's HTML.
# Line starts: "# " title, "## " section, "! " key line (steps, prompt style), "> " example prompt,
# "- " note; [text](url) is a link.
# "## template N: name" sections are per template. The node's selected one goes first and only its
# key lines and examples get the coloured band, so which-one-do-I-want reads at a glance.
# Consumes file text and the node's popup position; returns HTML
def usage_html(text, template_index=None):
    blocks = re.split(r"(?m)^(?=## )", text)
    intro, sections = blocks[0], blocks[1:]

    templates = [b for b in sections if b.startswith("## template ")]
    others = [b for b in sections if not b.startswith("## template ")]
    selected_start = f"## template {template_index}:"
    templates.sort(key=lambda b: not b.startswith(selected_start))

    band = "background-color: rgb(44, 54, 68); margin-top: 0px; margin-bottom: 0px; text-indent: 8px;"

    out = []
    highlight = True
    lines = [line.strip() for line in "".join([intro] + templates + others).splitlines()]
    for i, line in enumerate(lines):
        safe = html.escape(line, quote=False)
        safe = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a style="color: rgb(90, 160, 220);" href="\2">\1</a>', safe)

        if line.startswith("# "):
            out.append(f'<p style="font-size: 18px; font-weight: bold; color: {ui.Color.TEXT_SELECTED.value}; margin-bottom: 2px;">{safe[2:]}</p>')
        elif line.startswith("## "):
            highlight = line.startswith(selected_start) or not line.startswith("## template ")
            title = re.sub(r"^## template \d+: ", "", safe) if line.startswith("## template ") else safe[3:]
            out.append(f'<p style="font-size: 15px; font-weight: bold; color: {ui.Color.TEXT_SELECTED.value}; margin-top: 16px; margin-bottom: 3px;">{title}</p>')
        elif line.startswith("! "):
            style = f"font-size: 16px; font-weight: bold; color: rgb(235, 235, 235); {band}" if highlight else "margin-top: 2px; margin-bottom: 2px;"
            out.append(f'<p style="{style}">{safe[2:]}</p>')
        elif line.startswith("> "):  # escaped "> " is 5 characters
            style = f"font-size: 16px; font-weight: bold; font-style: italic; color: rgb(235, 235, 235); {band}" if highlight else "margin-left: 16px; margin-top: 2px; margin-bottom: 2px;"
            # A thin strip of band above and below a run of examples, so they don't sit squashed
            # between the bold key lines.
            spacer = f'<p style="font-size: 4px; {band}">&nbsp;</p>' if highlight else ""
            above = spacer if i == 0 or not lines[i - 1].startswith("> ") else ""
            below = spacer if i + 1 == len(lines) or not lines[i + 1].startswith("> ") else ""
            out.append(f'{above}<p style="{style}">{safe[5:]}</p>{below}')
        elif line.startswith("- "):
            out.append(f'<p style="margin-left: 16px; margin-top: 2px; margin-bottom: 2px;">&bull; {safe[2:]}</p>')
        elif line:
            out.append(f'<p style="margin-top: 2px; margin-bottom: 2px;">{safe}</p>')

    return "\n".join(out)


# Read a node's current Matchbox values without a job: the setup is only needed for a moment.
# Consumes node and the category's setup reader; returns the reader's parameter dict
def read_node_now(node, reader):
    folder = tempfile.mkdtemp(prefix="bce_usage_")
    try:
        path = os.path.join(folder, "setup.matchbox_node")
        node.save_node_setup(path)
        return reader(path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# The node's Usage window: what the artist just forgot, one right-click away.
# Stays up until closed (exec, like the launch dialog): a floating window sinks under Flame on the
# first click back in the UI. Enter or Esc closes it; text can be selected and copied first.
# Consumes shader name (names the file) and the node's popup position, if the node has one
def usage_dialog(shader_name, template_index=None):
    path = os.path.join(BCE_HOME, "docs", "usage", shader_name.replace(" ", "_") + ".md")
    if not os.path.isfile(path):
        msg(f"No usage notes for {shader_name}: {path}", "warning", 8)
        return

    with open(path, "r", encoding="utf-8") as f:
        text = f.read()

    window = ui.QtWidgets.QDialog()
    window.setWindowTitle(f"{shader_name} Usage")
    window.setWindowFlags(window.windowFlags() | ui.QtCore.Qt.WindowStaysOnTopHint)
    window.setStyleSheet("QDialog { background-color: rgb(36, 36, 36); }")

    browser = ui.QtWidgets.QTextBrowser()
    browser.setOpenExternalLinks(True)
    browser.setFrameStyle(0)
    browser.setStyleSheet(f"background-color: rgb(36, 36, 36); color: {ui.Color.TEXT_BRIGHT.value}; font-family: {ui.PYFLAME_FONT}; font-size: 14px;")
    browser.setHtml(usage_html(text, template_index))

    # Tall enough to need no scrolling on a normal page; long notes scroll
    width = 620
    browser.ensurePolished()
    browser.document().setTextWidth(width)
    height = min(int(browser.document().size().height()) + 24, 860)

    layout = ui.QtWidgets.QVBoxLayout(window)
    layout.setContentsMargins(24, 16, 24, 16)
    layout.addWidget(browser)

    close_btn = ui.PyFlameButton(text="Close", connect=window.close, width=110, max_width=False, color=ui.Color.BLUE)
    close_btn.setDefault(True)
    layout.addSpacing(10)
    layout.addWidget(close_btn, alignment=ui.QtCore.Qt.AlignHCenter)

    window.resize(width + 48, height + 80)
    close_btn.setFocus()
    window.exec()


# Ask before anything lands in Batch (called by each category's prepare_job, before its Write branch).
# Cancel, or a backend that isn't ready, removes the new job folder so nothing is left behind.
# Consumes new job + manifest (settings hold the Matchbox size); returns True to go ahead
def confirm_launch(job, manifest, node_name="BCE", show_size=True, lines=None):
    mode = job["cfg"].get("backend_mode", "local")

    result_size = None
    settings = manifest.get("settings") or {}
    w = int(settings.get("width") or 0)
    h = int(settings.get("height") or 0)
    if show_size and w and h:
        result_size = compute_result_size(manifest, w, h)

    # Still nodes: each iteration is one version (next seed) on its own frame of the result clip
    iterations = settings.get("iterations")
    if iterations and not manifest.get("clip"):
        n = int(iterations)
        lines = [f"Iterations {n}: {n} version{'s' if n != 1 else ''}, one per frame of the result clip (seed +1 each)"] + (lines or [])

    if preflight_backend(mode) and launch_dialog(result_size, node_name, mode, lines, build=bool(manifest.get("clip"))) == "Launch":
        return True

    msg("launch cancelled", "info", 5)
    shutil.rmtree(job["job_dir"], ignore_errors=True)
    return False


# Launch a prepared job: render source, write result OpenClip, start backend.
# The artist already said Launch in confirm_launch, before the Write branch was built.
# A relaunch is just Launch AI Workflow on the BCE node again (a new job).
# Consumes job dir and its source Write node; mutates Batch compass state
def launch_job(job_dir, node):
    try:
        job_id = os.path.basename(job_dir)
        dbg(f"launch node={str(getattr(node, 'name', ''))} job_dir={job_dir}")

        manifest_path, api_json = check_files(job_dir)
        if not manifest_path:
            return

        cfg = load_config()

        # The dialog's size came from the Matchbox setup (the source Write is fed by the BCE node);
        # checked against the rendered frame below.
        manifest = load_manifest(manifest_path)
        settings = manifest.get("settings") or {}
        planned_w = int(settings.get("width") or 0)
        planned_h = int(settings.get("height") or 0)

        # 1) render source write node (writes source_frame plate + .clip)
        render_write_node(node)

        # An empty input (Flame has already yelled about it) or a bad Write ends here,
        # rather than as a missing-file error further down.
        files = manifest.get("files") or {}
        src_clip = os.path.join(job_dir, "source_frame", f"{files.get('source')}.clip")
        if not _wait_for_file(src_clip):
            msg(f"source render wrote nothing: check what feeds the BCE node. Write node: {node.name}", "error", 15)
            set_compass_color_for_job(job_id, BCE_COLOR_FAILED)
            return

        # Flame leaves the tag out of the .clip for an Unknown source.
        with open(src_clip, "r", encoding="utf-8") as f:
            tag = re.search(r"<colourSpace[^>]*>([^<]*)<", f.read())
        tag = tag.group(1).strip() if tag else ""
        if tag.lower() in ("", "unknown"):
            msg("!! WARNING: the source going out is tagged Unknown, and the result will be too. Tag it before the BCE node if you know what it is.", "warning", 20)
        elif manifest.get("warn_linear") and any(word in tag.lower() for word in ("linear", "acescg", "aces2065")):
            msg(f"!! WARNING: the source is tagged {tag}. This model wants Rec.709 or ACEScct in, linear comes back with lifted shadows and shifted colour. Convert before the BCE node, or Cancel AI Workflow.", "warning", 20)

        # 2) result size from the real source frame, and the result OpenClip
        job_id_short = manifest.get("job_id_short")
        iters = int(((manifest.get("settings") or {}).get("iterations")) or 1)
        files = manifest.get("files") or {}
        source_name_base = files.get("source")
        result_name_base = files.get("result")

        # Whole-clip jobs (LTX): the result is one frame per source frame, not one per iteration.
        # fps comes from the freshly rendered source .clip; the runner patches it into [BCE:FPS].
        clip = manifest.get("clip")
        if clip:
            iters = int(clip["frames"])
            src_clip = os.path.join(job_dir, "source_frame", f"{source_name_base}.clip")
            fps, _fps_arg = read_clip_rate(src_clip)
            clip["fps"] = math.trunc(fps * 1000) / 1000
            save_manifest(manifest_path, manifest)

        src_w, src_h = source_plate_size(job_dir, manifest, api_json)
        if (src_w, src_h) != (planned_w, planned_h):
            msg(f"WARNING: source rendered at {src_w}x{src_h}, the dialog said {planned_w}x{planned_h}. Using {src_w}x{src_h}.", "warning", 15)
        result_size = compute_result_size(manifest, src_w, src_h)

        result_clip = write_result_openclip(
            job_dir,
            job_id_short,
            iters,
            api_json,
            ext="exr",
            node_name="BCE",
            result_size=result_size,
            source_name_base=source_name_base,
            result_name_base=result_name_base,
        )
        if not result_clip:
            msg("launch stopped: result OpenClip was not created", "error", 8)
            return

        # 3) launch backend runner
        if not run_backend(api_json, cfg):
            return

        set_compass_color_for_job(job_id, BCE_COLOR_LAUNCHED)

    except Exception as e:
        msg(f"launch failed: {e}", "error", 10)


#-------------------------------------
# OpenClip patching for result import
#-------------------------------------

# Wait briefly for Flame-rendered files to appear on disk
# Consumes path/timeout; returns True when file exists
def _wait_for_file(path, timeout_s=3.0):
    t0 = time.time()
    while (time.time() - t0) < timeout_s:
        if os.path.exists(path):
            return True
        time.sleep(0.1)
    return False


# Read playback FPS from Flame's rendered source OpenClip.
# Used by SAM transport-movie generation after the Write node renders.
# Read a single numeric rate value from an OpenClip XML tag
# Consumes XML string and tag name; returns float or None
def _read_rate_value(xml, tag_name):
    m = re.search(
        rf"<{tag_name}[^>]*>\s*<numerator>([^<]+)</numerator>\s*<denominator>([^<]+)</denominator>\s*</{tag_name}>",
        xml,
        re.DOTALL,
    )
    if m:
        num_text = m.group(1).strip()
        den_text = m.group(2).strip()
        num = float(num_text)
        den = float(den_text)
        if den:
            return (num / den), f"{num_text}/{den_text}"

    m = re.search(rf"<{tag_name}[^>]*>([^<]+)</{tag_name}>", xml)
    if m:
        value_text = m.group(1).strip()
        return float(value_text), value_text

    return None, None


# Read the edit rate from a source OpenClip file
# Consumes clip path; returns (fps float, fps_arg string)
def read_clip_rate(clip_path):
    with open(clip_path, "r", encoding="utf-8") as f:
        xml = f.read()

    for tag_name in ("editRate", "sampleRate"):
        fps, fps_arg = _read_rate_value(xml, tag_name)
        if fps is not None:
            return fps, fps_arg

    return 24.0, "24"



# Render source, build transport movie, and start backend for a video job
# Consumes selection and meta key; drives render, ffmpeg, and runner
def launch_video_transport_job(selection, meta_key="sam", require_cloud=False, label="SAM", confirmed=False):
    try:
        job_id, job_dir, node = get_job_id(selection)
        if not job_dir:
            return

        manifest_path, api_json = check_files(job_dir)
        if not manifest_path:
            return

        cfg = load_config()
        render_mode = cfg.get("backend_mode", "local")

        if require_cloud and render_mode != "cloud":
            msg(f"BCE {label} currently supports Cloud mode only.", "error", 8)
            return

        if not preflight_backend(render_mode):
            return

        manifest = load_manifest(manifest_path)
        files = manifest.get("files") or {}
        source_name_base = files.get("source")
        if not source_name_base:
            msg(f"{label} manifest missing files.source", "error", 8)
            return

        # Confirm before the source render, so a Cancel costs nothing.
        if not confirmed and launch_dialog(None, label, render_mode) != "Launch":
            msg("launch cancelled", "info", 5)
            return

        transport_path = _transport_movie_path(job_dir, manifest)
        source_dir = os.path.join(job_dir, "source_frame")
        if not _transport_is_current(transport_path, source_dir):
            render_write_node(node)

        clip_path = os.path.join(job_dir, "source_frame", f"{source_name_base}.clip")
        if not os.path.isfile(clip_path):
            msg(f"{label} source .clip missing: {clip_path}", "error", 8)
            return

        fps, fps_arg = read_clip_rate(clip_path)
        manifest_fps = math.trunc(fps * 1000) / 1000

        manifest.setdefault(meta_key, {})["fps"] = manifest_fps
        manifest.setdefault(meta_key, {})["transport_path"] = transport_path
        save_manifest(manifest_path, manifest)

        transport_path = build_transport_movie(job_dir, manifest, fps, fps_arg=fps_arg)

        manifest = load_manifest(manifest_path)
        manifest.setdefault(meta_key, {})["fps"] = manifest_fps
        manifest.setdefault(meta_key, {})["transport_path"] = transport_path
        save_manifest(manifest_path, manifest)

        # SAM Mask comes back as a PNG sequence, one per source frame: the result .clip
        # (made from the source .clip, so it keeps its rate) is what Results Import loads.
        sam = manifest.get(meta_key) or {}
        if sam.get("next_action") == "render":
            settings = manifest.get("settings") or {}
            result_clip = write_result_openclip(
                job_dir,
                manifest.get("job_id_short"),
                int(sam["frames"]),
                api_json,
                ext="png",
                node_name=label,
                result_size={"out_w": settings.get("width"), "out_h": settings.get("height")},
                source_name_base=source_name_base,
                result_name_base=files.get("result"),
            )
            if not result_clip:
                msg("launch stopped: result OpenClip was not created", "error", 8)
                return

        if not run_backend(api_json, cfg):
            return

        set_compass_color_for_job(job_id, BCE_COLOR_LAUNCHED)

        msg(f"{label} launch complete.", "info", 8)
        dbg(f"fps={fps}")
        dbg(f"transport={transport_path}")

    except Exception as e:
        msg(f"{label} launch failed: {e}", "error", 10)


# Create the result OpenClip expected by Flame import
# Consumes job paths/API/result_size; writes .clip and returns its path
def write_result_openclip(
    job_dir,
    job_id_short,
    iters,
    api_json,
    ext=None,
    node_name="BCE",
    result_size=None,
    source_name_base=None,
    result_name_base=None,
):
    _src_ext, out_ext = read_api_io_exts(api_json)
    if ext is None:
        ext = out_ext

    if not source_name_base:
        msg(f"{node_name} source_name_base is required before writing result .clip", "error", 8)
        return None
    if not result_name_base:
        msg(f"{node_name} result_name_base is required before writing result .clip", "error", 8)
        return None

    src_openclip = os.path.join(job_dir, "source_frame", f"{source_name_base}.clip")
    dst_clip     = os.path.join(job_dir, "comfy_out",   f"{result_name_base}.clip")

    if not _wait_for_file(src_openclip, timeout_s=3.0):
        msg(f"missing source .clip: {src_openclip}", "error", 8)
        return None

    if result_size is None:
        msg(f"could not determine {node_name} result size", "error", 8)
        return None

    out_w = int(result_size.get("out_w") or 0)
    out_h = int(result_size.get("out_h") or 0)

    with open(src_openclip, "r", encoding="utf-8") as f:
        xml = f.read()

    xml = re.sub(
        rf'(<name type="string">){re.escape(source_name_base)}(</name>)',
        lambda m: m.group(1) + result_name_base + m.group(2),
        xml
    )

    xml = re.sub(
        r'(<width type="uint">)\d+(</width>)',
        lambda m: m.group(1) + str(out_w) + m.group(2),
        xml,
        count=1
    )

    xml = re.sub(
        r'(<height type="uint">)\d+(</height>)',
        lambda m: m.group(1) + str(out_h) + m.group(2),
        xml,
        count=1
    )

    seq_path = os.path.join(job_dir, "comfy_out", f"{result_name_base}.[0001-{int(iters):04d}].{ext}")

    xml = re.sub(
        r'(<path encoding=")(file|pattern)(">).*?(</path>)',
        lambda m: m.group(1) + "pattern" + m.group(3) + seq_path + m.group(4),
        xml,
        count=1,
        flags=re.DOTALL
    )

    # Flame writes no colourSpace at all for an Unknown source, and a .clip with no tag imports as
    # the project default (ACEScg here). The result gets the tag of what went out, so say Unknown.
    if "<colourSpace" not in xml:
        xml = re.sub(
            r'(\s*)<fieldDominance',
            lambda m: f'{m.group(1)}<colourSpace type="string">Unknown</colourSpace>{m.group(1)}<fieldDominance',
            xml
        )

    os.makedirs(os.path.dirname(dst_clip), exist_ok=True)
    with open(dst_clip, "w", encoding="utf-8") as f:
        f.write(xml)

    dbg(f"wrote result .clip: {dst_clip} ({out_w}x{out_h})")
    return dst_clip


#-------------------------------------
# Result import
#-------------------------------------

# Results Import on a job with no result: say whether it failed or is still going
# Consumes job dir; shows a message
def job_not_ready(job_dir):
    failed_flag = os.path.join(job_dir, "comfy", "failed.flag")
    if os.path.exists(failed_flag):
        with open(failed_flag, "r", encoding="utf-8") as f:
            msg(f"this job failed: {f.read().strip()}. Log: {os.path.join(job_dir, 'comfy', 'runner.log')}", "error", 15)
    else:
        msg("not ready: no result yet", "info", 5)


# Import completed BCE result clip and update job compass state
# Consumes selection/result_size; imports clip and mutates compass colour
def import_result(selection, node_name="BCE", result_size=None):
    job_id, job_dir, _node = get_job_id(selection)
    if not job_dir:
        return

    done_flag = os.path.join(job_dir, "comfy", "done.flag")
    if not os.path.exists(done_flag):
        job_not_ready(job_dir)
        return

    manifest_path = os.path.join(job_dir, "manifest.json")
    manifest = load_manifest(manifest_path)
    files = manifest.get("files") or {}
    result_name_base = files.get("result")
    if not result_name_base:
        msg("missing files.result", "error", 8)
        return

    clip = os.path.join(job_dir, "comfy_out", f"{result_name_base}.clip")
    if not os.path.exists(clip):
        msg(f"missing result .clip: {clip}", "error", 8)
        return

    reel_name = "BCE Renders"
    if reel_name not in [r.name for r in flame.batch.reels]:
        flame.batch.create_reel(reel_name)

    prev_cache_mode = None
    try:
        prev_cache_mode = flame.mediahub.files.options.cache_mode
    except Exception:
        pass

    try:
        flame.mediahub.files.options.cache_mode = True
    except Exception:
        pass

    try:
        # BCE forces MediaHub cache during import and restores the user's setting afterward.
        names_before = {str(n.name) for n in flame.batch.nodes}
        try:
            flame.batch.import_clip(clip, reel_name)
        finally:
            if prev_cache_mode is not None:
                try:
                    flame.mediahub.files.options.cache_mode = prev_cache_mode
                except Exception:
                    pass

        for n in flame.batch.nodes:
            if str(n.name) not in names_before:
                try:
                    n.pos_y.set_value(n.pos_y.get_value() - 40)
                except Exception:
                    pass

        set_compass_color_for_job(job_id, BCE_COLOR_IMPORTED)

        if result_size and result_size.get("show_axis_offset"):
            x = float(result_size.get("x_offset") or 0.0)
            y = float(result_size.get("y_offset") or 0.0)
            msg(f"IMPORT DONE: AXIS OFFSET  X= {x:.0f}  Y= {y:.0f}", "info", 12)

    except Exception as e:
        msg(f"import failed: {e}", "error", 10)


#-------------------------------------
# Backend and Batch state helpers
#-------------------------------------

# Return whether a TCP port accepts a quick connection
# Check whether a TCP port is accepting connections
# Consumes host/port/timeout; returns bool
def _tcp_listening(host, port, timeout_s=1.0):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout_s):
            return True
    except Exception:
        return False


# Check the selected backend is in a sane state before starting/submitting
# Verify the configured backend is reachable before launch
# Consumes render mode; shows error and returns False if not ready
# Count live local BCE jobs (waiting or running) from the runners' tickets in .local_queue
# Same liveness test as bce_runner.runner_alive: an old pid after a reboot isn't a runner.
def local_queue_count(cfg):
    queue_dir = os.path.join(cfg.get("work_root", DEFAULT_WORK_ROOT), ".local_queue")
    if not os.path.isdir(queue_dir):
        return 0
    count = 0
    for name in os.listdir(queue_dir):
        try:
            with open(os.path.join(queue_dir, name), "r", encoding="utf-8") as f:
                pid = int(json.load(f)["pid"])
            os.kill(pid, 0)
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                count += b"bce_runner" in f.read()
        except Exception:
            continue
    return count


def preflight_backend(render_mode):
    cfg = load_config()
    mode = (render_mode or cfg.get("backend_mode") or DEFAULT_BACKEND_MODE).strip().lower()

    if mode == "local":
        if not cfg.get("comfy_root") or not cfg.get("comfy_py"):
            msg(
                "Local backend is not configured.\n"
                "Open BCE Config and set Comfy Root and Comfy Python.",
                "error",
                8,
            )
            return False
        # Local jobs queue in the runner (bce_runner.wait_local_turn). A busy port with no BCE job
        # queued is someone's everyday Comfy. The cap (10) stops a lunch-break pile-up on the GPU.
        queued = local_queue_count(cfg)
        if queued >= int(cfg.get("local_queue_max", 10)):
            msg(f"Local queue is full: {queued} BCE jobs waiting or running. Let some finish, or Cancel AI Workflow.", "error", 10)
            return False
        if not queued and _tcp_listening("127.0.0.1", 8188, timeout_s=0.5):
            msg("Local ComfyUI is already using port 8188.", "error", 8)
            msg("Close the existing ComfyUI process, or restart it cleanly, then try BCE again.", "error", 8)
            return False
        return True

    if mode == "lan":
        host = str(cfg.get("lan_host", "")).strip()
        port = str(cfg.get("lan_port", DEFAULT_LAN_PORT)).strip() or DEFAULT_LAN_PORT
        if not host or not _tcp_listening(host, int(port), timeout_s=2.0):
            msg(f"LAN ComfyUI is not reachable at {host}:{port}.", "error", 8)
            msg("Start or check the LAN ComfyUI server, then try BCE again.", "error", 8)
            return False
        return True

    if mode == "cloud":
        cloud_url = str(cfg.get("cloud_url", "")).strip()
        cloud_api_key = str(cfg.get("cloud_api_key", "")).strip()
        if not cloud_url or not cloud_api_key:
            msg("Cloud backend is not ready.", "error", 8)
            msg("Check the API key and backend settings in BCE Setup, then try again.", "error", 8)
            return False
        return True

    msg(f"Unknown backend mode: {mode}", "error", 8)
    return False

# Return a unique Batch node name based on existing names
# Consumes existing names and desired name; returns safe unique name
def make_unique_name(existing_names, new_name):
    if new_name not in existing_names:
        return new_name

    counter = 1
    while True:
        potential_name = f"{new_name}_{counter}"
        if potential_name not in existing_names:
            return potential_name
        counter += 1


# Locate the launch compass for a prepared job
# Consumes job_id; returns compass node or None
def find_compass_for_job(job_id):
    # The launch time (HHMMSS) anywhere in the name, not touching other digits, so an artist
    # can add text to the compass ("CleanPlate305_154455 8 steps") and it still goes green.
    # Compass nodes only: the job's Write node carries the same time in its name.
    stamp = re.compile(rf"(?<!\d){job_label('', job_id)}(?!\d)")
    for n in flame.batch.nodes:
        if not isinstance(n, flame.PyCompassNode):
            continue
        try:
            name = str(n.name)[1:-1]
        except Exception:
            continue

        if stamp.search(name):
            return n

    return None


# Update the launch compass colour for job state feedback
# Consumes job_id and colour tuple; returns whether a compass was updated
def set_compass_color_for_job(job_id, colour):
    comp = find_compass_for_job(job_id)
    if not comp:
        return False

    try:
        comp.colour = colour
        return True
    except Exception:
        return False


# Start the BCE runner process for the API job (the launch dialog was already answered)
# Consumes API JSON/config; writes runner log and spawns backend
def run_backend(api_json, cfg=None):
    if cfg is None:
        cfg = load_config()

    mode = cfg.get("backend_mode", "local")

    comfy_root = cfg.get("comfy_root") or ""
    comfy_py   = cfg.get("comfy_py") or ""
    runner_py  = cfg.get("runner_py") or RUNNER_PY

    cloud_url = str(cfg.get("cloud_url", "")).strip()
    cloud_api_key = str(cfg.get("cloud_api_key", "")).strip()

    job_dir = os.path.dirname(os.path.dirname(api_json))
    runner_log = os.path.join(job_dir, "comfy", "runner.log")

    dbg("launching BCE runner...")
    print("[BCE] runner starting in the background", flush=True)

    env = os.environ.copy()
    env["BCE_COMFY_ROOT"] = comfy_root
    env["BCE_COMFY_PY"] = comfy_py
    env["BCE_BACKEND_MODE"] = mode
    env["BCE_LAN_HOST"] = str(cfg.get("lan_host", "")).strip()
    env["BCE_LAN_PORT"] = str(cfg.get("lan_port", "8188")).strip()
    env["BCE_CLOUD_URL"] = cloud_url
    env["BCE_CLOUD_API_KEY"] = cloud_api_key
    env["BCE_CLOUD_DEPLOYMENT"] = str(cfg.get("cloud_deployment_id", "")).strip()
    # A sound turned off in Setup reaches the runner as no sound at all.
    env["BCE_DONE_SOUND"] = str(cfg.get("done_sound", "")).strip() if cfg.get("done_sound_on", True) else ""
    env["BCE_FAIL_SOUND"] = str(cfg.get("fail_sound", "")).strip() if cfg.get("fail_sound_on", True) else ""

    try:
        f = open(runner_log, "w")
        f.write("[BCE] runner invoked\n")
        f.write(f"[BCE] api_json={api_json}\n")
        f.write(f"[BCE] BCE_COMFY_ROOT={env['BCE_COMFY_ROOT']}\n")
        f.write(f"[BCE] BCE_COMFY_PY={env['BCE_COMFY_PY']}\n")
        f.write(f"[BCE] BCE_BACKEND_MODE={env['BCE_BACKEND_MODE']}\n")
        f.write(f"[BCE] BCE_LAN_HOST={env['BCE_LAN_HOST']}\n")
        f.write(f"[BCE] BCE_LAN_PORT={env['BCE_LAN_PORT']}\n")
        f.write(f"[BCE] BCE_CLOUD_URL={env['BCE_CLOUD_URL']}\n")
        f.write(f"[BCE] BCE_CLOUD_API_KEY={'set' if env['BCE_CLOUD_API_KEY'] else ''}\n")
        f.write(f"[BCE] BCE_CLOUD_DEPLOYMENT={env['BCE_CLOUD_DEPLOYMENT']}\n")
        f.flush()

        runner = subprocess.Popen(
            [sys.executable, runner_py, api_json],
            env=env,
            cwd=job_dir,
            stdout=f,
            stderr=f,
        )

        dbg("runner started")
        watch_job(job_dir, runner.pid)
        return True

    except Exception as e:
        msg(f"runner failed to start: {e}", "error", 10)
        return False


#-------------------------------------
# Job watch: progress and done/failed notices
#-------------------------------------

# The runner stays detached and leaves files in <job>/comfy/: status.txt (latest line), done.flag,
# failed.flag (the reason). A QTimer reads them here, so Flame hears back without blocking anything.
# Pattern from logik_backdoor and smart_batch_autosave on the Logik Portal.
#
# The timer belongs to the QApplication and keeps its job list as a Qt property, so Refresh Python
# Hooks finds the same timer again instead of starting a second one and forgetting running jobs.
JOB_WATCH_NAME = "bce_job_watch"
JOB_WATCH_MS = 3000


# Add a started runner to the watch list
# Consumes job dir and runner pid; starts the timer if it's idle
def watch_job(job_dir, pid):
    manifest = load_manifest(os.path.join(job_dir, "manifest.json"))
    job = {
        "dir": job_dir,
        "pid": pid,
        "label": job_label(manifest.get("node", "BCE"), manifest.get("job_id", "")),
        "started": time.time(),
        "status": "",
        "warned": 0,
    }

    app = ui.QtWidgets.QApplication.instance()
    timer = app.findChild(ui.QtCore.QTimer, JOB_WATCH_NAME)
    if timer is None:
        timer = ui.QtCore.QTimer(app)
        timer.setObjectName(JOB_WATCH_NAME)
        timer.setInterval(JOB_WATCH_MS)
    else:
        timer.timeout.disconnect()  # may be the tick of a module since refreshed
    timer.timeout.connect(_job_watch_tick)

    timer.setProperty("jobs", json.dumps(json.loads(timer.property("jobs") or "[]") + [job]))
    timer.start()


# Timer tick: check each watched job, keep the ones still running
# A tick that raises would repeat every few seconds, so errors go to the app log and the tick carries on.
def _job_watch_tick():
    try:
        timer = ui.QtWidgets.QApplication.instance().findChild(ui.QtCore.QTimer, JOB_WATCH_NAME)
        running = [job for job in json.loads(timer.property("jobs") or "[]") if not _check_job(job)]
        timer.setProperty("jobs", json.dumps(running))
        if not running:
            timer.stop()
    except Exception as e:
        print(f"[BCE] job watch: {e}")


# Read one job's files and post a notice when something changed
# Consumes a watch entry (updates its status); returns True when the job is over
def _check_job(job):
    comfy_dir = os.path.join(job["dir"], "comfy")
    runner_log = os.path.join(comfy_dir, "runner.log")
    label = job["label"]
    job_id = os.path.basename(job["dir"])

    # Alive is read before the flags: a runner that exits between the two still shows its flag.
    alive = _runner_alive(job["pid"])

    warnings_path = os.path.join(comfy_dir, "warnings.txt")
    if os.path.exists(warnings_path):
        with open(warnings_path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        for line in lines[job["warned"]:]:
            _job_notice(job_id, f"!! {label} WARNING: {line}", "warning", 20)
        job["warned"] = len(lines)

    if os.path.exists(os.path.join(comfy_dir, "done.flag")):
        took = int(time.time() - job["started"])
        _job_notice(job_id, f"{label} done in {took // 60}m {took % 60:02d}s. Results Import is ready.", "info", 15, BCE_COLOR_DONE)
        return True

    # Before failed: a cancelled runner leaves only this flag, and no sound.
    cancelled_flag = os.path.join(comfy_dir, "cancelled.flag")
    if os.path.exists(cancelled_flag):
        with open(cancelled_flag, "r", encoding="utf-8") as f:
            note = f.read().strip()
        _job_notice(job_id, f"{label} {note}", "warning", 15, BCE_COLOR_CANCELLED)
        return True

    failed_flag = os.path.join(comfy_dir, "failed.flag")
    if os.path.exists(failed_flag):
        with open(failed_flag, "r", encoding="utf-8") as f:
            reason = f.read().strip()
        _job_notice(job_id, f"{label} FAILED: {reason}. Log: {runner_log}", "error", 30, BCE_COLOR_FAILED)
        return True

    if not alive:
        _job_notice(job_id, f"{label} stopped without a result. Log: {runner_log}", "error", 30, BCE_COLOR_FAILED)
        return True

    status_path = os.path.join(comfy_dir, "status.txt")
    if os.path.exists(status_path):
        with open(status_path, "r", encoding="utf-8") as f:
            status = f.read().strip()
        # Console on a phase change only: "running 82s SamplerCustomAdvanced 2/8" and "running 93s
        # SamplerCustomAdvanced 4/8" are one phase (numbers ignored), so a job posts ~10 lines,
        # not one every 10 s. Sampler steps are dropped; runner.log keeps the full heartbeat.
        # A Build job's sampler percent ("12%", "25%", ...) counts as a new phase, so each step posts.
        phase = " ".join(word for word in status.split() if word.endswith("%") or not any(c.isdigit() for c in word))
        if status and phase != job.get("phase") and not status.startswith(("BUILD=", "frames=")):
            job["phase"] = phase
            job["status"] = " ".join(word for word in status.split() if not re.fullmatch(r"\d+/\d+", word))
            _job_notice(job_id, f"{label}: {job['status']}", "info", 5)

    return False


# True while the runner process runs. waitpid also clears the finished child, so it can't linger
# as a zombie that still looks alive. Not our child any more (already cleared) = finished.
def _runner_alive(pid):
    try:
        return os.waitpid(pid, os.WNOHANG)[0] == 0
    except ChildProcessError:
        return False


# Post a notice from Flame's idle loop: flame.* calls from a timer mid-render can take Flame down.
# A busy Flame shows it a little late. The done and fail sounds come from the runner, right on time.
def _job_notice(job_id, text, level, timeout, colour=None):
    def post():
        msg(text, level, timeout)
        if colour:
            set_compass_color_for_job(job_id, colour)

    flame.schedule_idle_event(post)


#-------------------------------------
# Main Menu (Setup)
#-------------------------------------

# Stop a running job: the runner gets SIGTERM, cancels the prompt where it runs (local Comfy shut
# down, LAN prompt dropped, Cloud/Build job cancelled) and leaves cancelled.flag for the watcher.
# Only jobs this Flame launched are known here: the list lives with the job watch timer.
def cancel_job(selection=None, *args, **kwargs):
    timer = ui.QtWidgets.QApplication.instance().findChild(ui.QtCore.QTimer, JOB_WATCH_NAME)
    jobs = json.loads(timer.property("jobs") or "[]") if timer else []
    jobs = [job for job in jobs if _runner_alive(job["pid"])]
    if not jobs:
        msg("no BCE job running", "info", 5)
        return

    # Our own dialog, not Flame's: Flame's takes three buttons and crams the job names into them.
    # Per job: a short toggle (lit when picked, like the Setup sound buttons) and the job's name
    # and last status beside it. A single job comes pre-picked. Esc or closing = keep running.
    picked = []
    window = ui.QtWidgets.QDialog()
    window.setWindowTitle("BCE Cancel AI Workflow")
    window.setWindowFlags(window.windowFlags() | ui.QtCore.Qt.WindowStaysOnTopHint)
    window.setStyleSheet("QDialog { background-color: rgb(36, 36, 36); }")

    layout = ui.QtWidgets.QVBoxLayout(window)
    layout.setSizeConstraint(ui.QtWidgets.QLayout.SizeConstraint.SetFixedSize)  # hug the contents, no empty band
    layout.setContentsMargins(24, 20, 24, 16)
    title = ui.QtWidgets.QLabel("Cancel which job?")
    title.setStyleSheet(f"color: {ui.Color.TEXT_BRIGHT.value};")
    layout.addWidget(title)
    layout.addSpacing(6)

    grid = ui.QtWidgets.QGridLayout()
    grid.setHorizontalSpacing(14)
    rows = []
    for i, job in enumerate(jobs):
        toggle = ui.PyFlamePushButton(text="Cancel", button_checked=len(jobs) == 1, width=90, max_width=False)
        name = ui.QtWidgets.QLabel(f"{html.escape(job['label'])}&nbsp;&nbsp;&nbsp;<span style=\"color: rgb(150, 150, 150);\">{html.escape(job.get('status') or 'starting')}</span>")
        name.setStyleSheet(f"color: {ui.Color.TEXT_BRIGHT.value};")
        grid.addWidget(toggle, i, 0)
        grid.addWidget(name, i, 1)
        rows.append((toggle, job))
    layout.addLayout(grid)

    def cancel_picked():
        picked.extend(job for toggle, job in rows if toggle.isChecked())
        window.close()

    keep_btn = ui.PyFlameButton(text="Never Mind", connect=window.close, width=130, max_width=False)
    cancel_btn = ui.PyFlameButton(text="Cancel Jobs", connect=cancel_picked, width=130, max_width=False, color=ui.Color.BLUE)
    keep_btn.setAutoDefault(False)
    cancel_btn.setAutoDefault(False)

    buttons = ui.QtWidgets.QHBoxLayout()
    buttons.addStretch()
    buttons.addWidget(keep_btn)
    buttons.addWidget(cancel_btn)
    layout.addSpacing(10)
    layout.addLayout(buttons)

    window.exec()

    for job in picked:
        os.kill(job["pid"], signal.SIGTERM)
        msg(f"cancelling {job['label']}...", "info", 5)


# Confirm and purge BCE job folders from the configured jobs root
# Consumes menu invocation; deletes job folders after user confirmation
def cleanup_jobs_dir(selection=None, *args, **kwargs):
    cfg = load_config()
    work_root = cfg.get("work_root", DEFAULT_WORK_ROOT).strip()

    if not work_root:
        msg("no work root set", "warning", 6)
        return

    jobs_root = work_root

    resp = flame.messages.show_in_dialog(
        title="BCE",
        message=f"{jobs_root}\n\n"
                f"{job_folder_summary(jobs_root)}\n\n"
                "This does not delete cached media.\n"
                "Jobs not yet imported lose their results.\n\n"
                "This can't be undone.\u00a0\u00a0\u00a0\u00a0\u00a0\u00a0"
                "Delete all jobs?",
        type="warning",
        buttons=["Cancel", "Remove"],
    )

    if resp != "Remove":
        msg("purge cancelled", "info", 5)
        return

    removed = purge_jobs(jobs_root)
    msg(f"purged {removed} job(s)", "info", 8)


# Register BCE main menu actions
# Consumed by Flame; returns setup and purge action descriptors
def get_main_menu_custom_ui_actions():
    return [
        {
            "name": "BCE",
            "hierarchy": [],
            "actions": [
                {
                    "name": "Setup and Config",
                    "execute": setup,
                    "minimumVersion": "2023.1",
                    "order": 1
                },
                {
                    "name": "Cancel AI Workflow",
                    "execute": cancel_job,
                    "minimumVersion": "2023.1",
                    "order": 2
                },
                {
                    "name": "Jobs Cache Cleanup",
                    "execute": cleanup_jobs_dir,
                    "minimumVersion": "2023.1",
                    "order": 3
                },
            ]
        }
    ]
