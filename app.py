from pathlib import Path
import sys
from tkinter import messagebox

from transcriptor_batch.context_menu import register_context_menu, unregister_context_menu


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--transcribe":
        from transcriptor_batch.single import run_single

        if len(sys.argv) < 3:
            messagebox.showerror("TranscriptorWV", "Falta la ruta del archivo que se debe transcribir.")
        else:
            try:
                run_single(Path(sys.argv[2]).resolve())
            except Exception as exc:
                messagebox.showerror("TranscriptorWV", str(exc))
    elif len(sys.argv) >= 2 and sys.argv[1] == "--register-context-menu":
        register_context_menu()
        messagebox.showinfo("TranscriptorWV", "Menú contextual registrado para este usuario.")
    elif len(sys.argv) >= 2 and sys.argv[1] == "--unregister-context-menu":
        unregister_context_menu()
        messagebox.showinfo("TranscriptorWV", "Menú contextual eliminado.")
    elif len(sys.argv) < 2 or sys.argv[1] == "--bulk":
        from transcriptor_batch.ui import TranscriptorApp

        TranscriptorApp().mainloop()
    else:
        messagebox.showerror("TranscriptorWV", "Argumento no reconocido.")
