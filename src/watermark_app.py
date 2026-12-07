import tkinter as tk
from tkinter import filedialog, messagebox
import subprocess
import os
import sys
import shutil
import urllib.request
import zipfile
import tempfile

FFMPEG_DOWNLOAD_URL = (
    "https://github.com/GyanD/codexffmpeg/releases/download/"
    "8.0.1/ffmpeg-8.0.1-essentials_build.zip"
)


def app_base_dir():
    """תיקיית האפליקציה (ליד ה-.exe או ליד הסקריפט)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_dir():
    """תיקיית משאבים זמנית של PyInstaller (כשמוטמע ב-.exe)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return app_base_dir()


def ffmpeg_cache_dir():
    """תיקיית מטמון מקומית להורדת FFmpeg אם חסר."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "WatermarkApp", "ffmpeg")
    os.makedirs(path, exist_ok=True)
    return path


def find_ffmpeg():
    """מחפש ffmpeg.exe: מוטמע → ליד התוכנה → PATH → מטמון."""
    candidates = [
        os.path.join(resource_dir(), "ffmpeg.exe"),
        os.path.join(app_base_dir(), "ffmpeg.exe"),
        os.path.join(
            app_base_dir(),
            "ffmpeg-8.0.1-essentials_build",
            "bin",
            "ffmpeg.exe",
        ),
        os.path.join(
            app_base_dir(), "..", "vendor",
            "ffmpeg-8.0.1-essentials_build", "bin", "ffmpeg.exe",
        ),
        os.path.join(ffmpeg_cache_dir(), "ffmpeg.exe"),
        shutil.which("ffmpeg"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def download_ffmpeg(status_callback=None):
    """מוריד FFmpeg essentials ומחלץ לתיקיית המטמון."""
    cache = ffmpeg_cache_dir()
    target = os.path.join(cache, "ffmpeg.exe")
    if os.path.isfile(target):
        return target

    if status_callback:
        status_callback("מוריד FFmpeg (פעם אחת), אנא המתן...")

    zip_path = os.path.join(tempfile.gettempdir(), "ffmpeg_essentials.zip")
    try:
        urllib.request.urlretrieve(FFMPEG_DOWNLOAD_URL, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                if name.replace("\\", "/").endswith("/bin/ffmpeg.exe"):
                    with zf.open(name) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    break
            else:
                raise FileNotFoundError("ffmpeg.exe לא נמצא בארכיון שהורד")
    finally:
        if os.path.isfile(zip_path):
            try:
                os.remove(zip_path)
            except OSError:
                pass

    if not os.path.isfile(target):
        raise FileNotFoundError("הורדת FFmpeg נכשלה")
    return target


def get_ffmpeg(status_callback=None):
    path = find_ffmpeg()
    if path:
        return path
    return download_ffmpeg(status_callback)


def select_input():
    filepath = filedialog.askopenfilename(
        title="בחר וידאו מקורי",
        filetypes=[("Video files", "*.mp4 *.mkv *.avi")]
    )
    if filepath:
        input_var.set(filepath)


def select_output():
    filepath = filedialog.asksaveasfilename(
        title="שמור וידאו כ...",
        defaultextension=".mp4",
        filetypes=[("MP4 file", "*.mp4")]
    )
    if filepath:
        output_var.set(filepath)


def process_video():
    input_file = input_var.get()
    output_file = output_var.get()
    watermark_text = text_var.get()

    if not input_file or not output_file or not watermark_text:
        messagebox.showwarning("שגיאה", "אנא ודא שכל השדות מלאים.")
        return

    try:
        ffmpeg_path = get_ffmpeg(status_callback=status_var.set)
        root.update()
    except Exception as e:
        status_var.set("שגיאה")
        messagebox.showerror(
            "שגיאה",
            "לא נמצא FFmpeg ולא ניתן להוריד אותו.\n"
            "בדקי חיבור לאינטרנט ונסה שוב.\n"
            f"פרטים: {e}",
        )
        return

    # היפוך הטקסט כדי שעברית תרוץ כראוי (מימין לשמאל) ב-FFmpeg
    reversed_text = watermark_text[::-1]

    # נתיב לגופן התומך בעברית (Arial מובנה בווינדוס)
    font_path = "C\\\\:/Windows/Fonts/arial.ttf"

    vf_filter = (
        f"drawtext=fontfile='{font_path}':text='{reversed_text}':"
        f"fontcolor=white@0.4:fontsize=50:x=(w-text_w)/2:y=(h-text_h)/2"
    )

    cmd = [
        ffmpeg_path,
        "-y",
        "-i", input_file,
        "-vf", vf_filter,
        "-c:a", "copy",
        output_file,
    ]

    try:
        status_var.set("מעבד וידאו, אנא המתן...")
        root.update()

        result = subprocess.run(
            cmd,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if result.returncode != 0:
            err = (result.stderr or b"").decode("utf-8", errors="replace")[-800:]
            raise RuntimeError(err or f"FFmpeg יצא עם קוד {result.returncode}")

        status_var.set("מוכן!")
        messagebox.showinfo("הצלחה", "הווידאו עם סימן המים נוצר בהצלחה!")
    except Exception as e:
        status_var.set("שגיאה")
        messagebox.showerror("שגיאה בהרצה", f"אירעה שגיאה בעיבוד הווידאו.\nפרטים: {e}")


# --- הגדרות ממשק המשתמש (GUI) ---
root = tk.Tk()
root.title("מוסיף סימן מים לווידאו")
root.geometry("400x300")
root.eval("tk::PlaceWindow . center")

input_var = tk.StringVar()
output_var = tk.StringVar()
text_var = tk.StringVar()
status_var = tk.StringVar(value="ממתין...")

tk.Label(root, text="קובץ מקור:").pack(pady=(10, 0))
tk.Entry(root, textvariable=input_var, width=50).pack()
tk.Button(root, text="בחר וידאו...", command=select_input).pack()

tk.Label(root, text="טקסט לסימן מים (למשל: 'עבור בית ספר אופק'):").pack(pady=(10, 0))
tk.Entry(root, textvariable=text_var, width=50).pack()

tk.Label(root, text="קובץ יעד (איפה לשמור):").pack(pady=(10, 0))
tk.Entry(root, textvariable=output_var, width=50).pack()
tk.Button(root, text="בחר מיקום שמירה...", command=select_output).pack()

tk.Button(
    root,
    text="🎬 צור וידאו",
    command=process_video,
    bg="lightblue",
    font=("Arial", 12, "bold"),
).pack(pady=20)

tk.Label(root, textvariable=status_var, fg="gray").pack()

root.mainloop()
