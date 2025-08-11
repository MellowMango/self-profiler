#!/usr/bin/env python3
"""
ChatGPT Takeout UI - Interactive interface for exporting ChatGPT conversations
"""

import os
import sys
import subprocess
import pathlib
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import threading
import json
import tempfile

class ChatGPTTakeoutUI:
    def __init__(self, root):
        self.root = root
        self.root.title("ChatGPT Takeout - Export Your Conversations")
        self.root.geometry("800x700")
        
        # Variables
        self.output_dir = tk.StringVar(value=str(pathlib.Path.home() / "Downloads"))
        self.max_conversations = tk.StringVar(value="0")  # 0 = all
        self.include_markdown = tk.BooleanVar(value=True)
        self.create_zip = tk.BooleanVar(value=True)
        
        self.create_widgets()
        
    def create_widgets(self):
        # Main container
        main_frame = ttk.Frame(self.root, padding="20")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Title
        title_label = ttk.Label(main_frame, text="ChatGPT Conversation Exporter", 
                               font=("Arial", 16, "bold"))
        title_label.grid(row=0, column=0, columnspan=2, pady=(0, 20))
        
        # Instructions section
        self.create_instructions_section(main_frame, 1)
        
        # Configuration section
        self.create_config_section(main_frame, 2)
        
        # Action buttons
        self.create_action_section(main_frame, 3)
        
        # Progress/output section
        self.create_output_section(main_frame, 4)
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(4, weight=1)
        
    def create_instructions_section(self, parent, row):
        # Instructions frame
        inst_frame = ttk.LabelFrame(parent, text="📋 How to Export Your ChatGPT Conversations", padding="15")
        inst_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 20))
        
        instructions = """1. Open ChatGPT in your browser (https://chatgpt.com)

2. Open Developer Tools (F12 or Cmd/Ctrl+Shift+I)

3. Go to the Network tab

4. If you don't see any requests, click on "ChatGPT" in the sidebar to load your conversations

5. Look for a request to "backend-api/conversations" 
   (If you don't see it, try refreshing or clicking between conversations)

6. Right-click on the "backend-api/conversations" request → Copy → Copy as cURL

7. Click "Paste cURL from Clipboard" below (or press Ctrl/Cmd+V)

8. Choose your export settings and click "Start Export"

💡 Tip: Use keyboard shortcuts - Ctrl/Cmd+V to paste, Ctrl/Cmd+O to open file

Note: The cURL contains your authentication tokens and cookies needed to access your conversations."""
        
        inst_text = tk.Text(inst_frame, height=12, wrap=tk.WORD, bg="#f8f9fa", fg="black", relief="flat")
        inst_text.insert("1.0", instructions)
        inst_text.config(state="disabled")
        inst_text.grid(row=0, column=0, sticky=(tk.W, tk.E))
        
        inst_frame.columnconfigure(0, weight=1)
        
    def create_config_section(self, parent, row):
        # Configuration frame
        config_frame = ttk.LabelFrame(parent, text="⚙️ Export Configuration", padding="15")
        config_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 20))
        
        # Output directory
        ttk.Label(config_frame, text="Export Directory:").grid(row=0, column=0, sticky=tk.W, pady=(0, 5))
        
        dir_frame = ttk.Frame(config_frame)
        dir_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 15))
        
        dir_entry = ttk.Entry(dir_frame, textvariable=self.output_dir, width=50)
        dir_entry.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 10))
        
        dir_button = ttk.Button(dir_frame, text="Browse...", command=self.browse_directory)
        dir_button.grid(row=0, column=1)
        
        dir_frame.columnconfigure(0, weight=1)
        
        # Max conversations
        ttk.Label(config_frame, text="Maximum Conversations (0 = all):").grid(row=2, column=0, sticky=tk.W, pady=(0, 5))
        
        conv_frame = ttk.Frame(config_frame)
        conv_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 15))
        
        conv_entry = ttk.Entry(conv_frame, textvariable=self.max_conversations, width=15)
        conv_entry.grid(row=0, column=0, padx=(0, 10))
        
        self.estimate_label = ttk.Label(conv_frame, text="Estimated size: ~0 MB", foreground="gray")
        self.estimate_label.grid(row=0, column=1, padx=(10, 0))
        
        # Bind to update estimates
        conv_entry.bind('<KeyRelease>', self.update_size_estimate)
        
        # Checkboxes
        check_frame = ttk.Frame(config_frame)
        check_frame.grid(row=4, column=0, columnspan=2, sticky=tk.W)
        
        ttk.Checkbutton(check_frame, text="Include Markdown files (.md)", 
                       variable=self.include_markdown).grid(row=0, column=0, sticky=tk.W, pady=2)
        
        ttk.Checkbutton(check_frame, text="Create ZIP archive", 
                       variable=self.create_zip).grid(row=1, column=0, sticky=tk.W, pady=2)
        
        config_frame.columnconfigure(1, weight=1)
        
    def create_action_section(self, parent, row):
        # Action buttons frame
        action_frame = ttk.Frame(parent)
        action_frame.grid(row=row, column=0, columnspan=2, pady=(0, 20))
        
        self.paste_button = ttk.Button(action_frame, text="📋 Paste cURL from Clipboard", 
                                      command=self.paste_curl)
        self.paste_button.grid(row=0, column=0, padx=(0, 10))
        
        self.file_button = ttk.Button(action_frame, text="📁 Load cURL from File", 
                                     command=self.load_curl_file)
        self.file_button.grid(row=0, column=1, padx=(0, 10))
        
        self.export_button = ttk.Button(action_frame, text="🚀 Start Export", 
                                       command=self.start_export, state="disabled")
        self.export_button.grid(row=0, column=2, padx=(10, 0))
        
        # Add tooltips for better UX (bind hover events)
        self._add_button_tooltips()
        
        # Status
        self.status_label = ttk.Label(action_frame, text="Ready - Please paste or load your cURL command")
        self.status_label.grid(row=1, column=0, columnspan=3, pady=(10, 0))
        
        # Configure status label colors (use configure to set colors)
        try:
            self.status_label.configure(foreground="orange")
        except:
            pass  # Some themes don't support foreground color
        
    def create_output_section(self, parent, row):
        # Output frame
        output_frame = ttk.LabelFrame(parent, text="📤 Export Progress", padding="10")
        output_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 0))
        
        # Progress bar
        self.progress = ttk.Progressbar(output_frame, mode='indeterminate')
        self.progress.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=(0, 10))
        
        # Output text
        self.output_text = scrolledtext.ScrolledText(output_frame, height=15, state="disabled", 
                                                    bg="white", fg="black")
        self.output_text.grid(row=1, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        output_frame.columnconfigure(0, weight=1)
        output_frame.rowconfigure(1, weight=1)
        
        # Store curl content
        self.curl_content = None
        
    def _add_button_tooltips(self):
        """Add hover effects and tooltips to buttons"""
        def on_enter(event, button, text):
            self.update_status(text, "blue")
            
        def on_leave(event, button):
            if self.curl_content:
                self.update_status("Ready to export", "green")
            else:
                self.update_status("Ready - Please paste or load your cURL command", "orange")
        
        # Bind hover events
        self.paste_button.bind("<Enter>", lambda e: on_enter(e, self.paste_button, "Click to paste cURL from clipboard"))
        self.paste_button.bind("<Leave>", lambda e: on_leave(e, self.paste_button))
        
        self.file_button.bind("<Enter>", lambda e: on_enter(e, self.file_button, "Click to browse for cURL file"))
        self.file_button.bind("<Leave>", lambda e: on_leave(e, self.file_button))
        
        self.export_button.bind("<Enter>", lambda e: on_enter(e, self.export_button, "Click to start exporting conversations"))
        self.export_button.bind("<Leave>", lambda e: on_leave(e, self.export_button))
        
    def _show_quick_feedback(self, button, success_text, duration_ms=800):
        """Show temporary success feedback on button"""
        original_text = button.cget("text")
        button.config(text=success_text)
        self.root.after(duration_ms, lambda: button.config(text=original_text))
        
    def browse_directory(self):
        try:
            current_dir = self.output_dir.get()
            # Ensure the initial directory exists
            if not os.path.exists(current_dir):
                current_dir = str(pathlib.Path.home())
            
            directory = filedialog.askdirectory(
                initialdir=current_dir,
                title="Select Export Directory"
            )
            if directory:
                self.output_dir.set(directory)
                self.log_message(f"📁 Export directory set to: {directory}")
        except Exception as e:
            messagebox.showerror("Error", f"Could not open directory browser: {e}")
            self.log_message(f"❌ Directory browser error: {e}")
            
    def update_size_estimate(self, event=None):
        try:
            max_conv = int(self.max_conversations.get()) if self.max_conversations.get() else 0
            if max_conv <= 0:
                self.estimate_label.config(text="Estimated size: Variable (depends on total conversations)")
            else:
                # Rough estimate: ~50KB per conversation JSON + ~20KB for markdown
                kb_per_conv = 70 if self.include_markdown.get() else 50
                total_mb = (max_conv * kb_per_conv) / 1024
                self.estimate_label.config(text=f"Estimated size: ~{total_mb:.1f} MB")
        except ValueError:
            self.estimate_label.config(text="Estimated size: Invalid number")
            
    def paste_curl(self):
        # Immediate visual feedback
        self.paste_button.config(text="📋 Loading...", state="disabled")
        self.update_status("Reading clipboard...", "orange")
        self.root.update_idletasks()
        
        def do_paste():
            try:
                # Try to get clipboard content
                self.curl_content = self.root.clipboard_get()
                if not self.curl_content or "curl" not in self.curl_content.lower():
                    self.root.after(0, lambda: messagebox.showerror("Error", "Clipboard doesn't contain a valid cURL command"))
                    self.root.after(0, self._reset_paste_button)
                    return
                
                self.root.after(0, lambda: self.log_message("✅ cURL command loaded from clipboard"))
                self.root.after(0, lambda: self.update_status("Ready to export", "green"))
                self.root.after(0, lambda: self.export_button.config(state="normal"))
                self.root.after(0, self._reset_paste_button)
                
            except tk.TclError:
                self.root.after(0, lambda: messagebox.showerror("Error", "Could not access clipboard"))
                self.root.after(0, self._reset_paste_button)
        
        # Run in thread for responsiveness
        threading.Thread(target=do_paste, daemon=True).start()
    
    def _reset_paste_button(self):
        self.paste_button.config(text="📋 Paste cURL from Clipboard", state="normal")
            
    def load_curl_file(self):
        # Immediate visual feedback
        self.file_button.config(text="📁 Opening...", state="disabled")
        self.update_status("Opening file dialog...", "orange")
        self.root.update_idletasks()
        
        def do_load():
            try:
                file_path = filedialog.askopenfilename(
                    title="Select cURL file",
                    filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
                )
                
                if not file_path:
                    self.root.after(0, self._reset_file_button)
                    self.root.after(0, lambda: self.update_status("Ready - Please paste or load your cURL command", "orange"))
                    return
                
                self.root.after(0, lambda: self.update_status(f"Reading file: {pathlib.Path(file_path).name}...", "orange"))
                
                with open(file_path, 'r', encoding='utf-8') as f:
                    self.curl_content = f.read()
                    
                if not self.curl_content or "curl" not in self.curl_content.lower():
                    self.root.after(0, lambda: messagebox.showerror("Error", "File doesn't contain a valid cURL command"))
                    self.root.after(0, self._reset_file_button)
                    return
                    
                self.root.after(0, lambda: self.log_message(f"✅ cURL command loaded from {pathlib.Path(file_path).name}"))
                self.root.after(0, lambda: self.update_status("Ready to export", "green"))
                self.root.after(0, lambda: self.export_button.config(state="normal"))
                self.root.after(0, self._reset_file_button)
                
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Error", f"Could not read file: {e}"))
                self.root.after(0, self._reset_file_button)
        
        # Run in thread for responsiveness
        threading.Thread(target=do_load, daemon=True).start()
    
    def _reset_file_button(self):
        self.file_button.config(text="📁 Load cURL from File", state="normal")
                
    def update_status(self, text, color=None):
        """Update status label with optional color"""
        self.status_label.config(text=text)
        if color:
            try:
                self.status_label.configure(foreground=color)
            except:
                pass  # Some themes don't support foreground color
    
    def log_message(self, message):
        self.output_text.config(state="normal")
        self.output_text.insert(tk.END, f"{message}\n")
        self.output_text.see(tk.END)
        self.output_text.config(state="disabled")
        self.root.update_idletasks()
        
    def start_export(self):
        if not self.curl_content:
            messagebox.showerror("Error", "No cURL command loaded")
            return
        
        # Immediate visual feedback
        self.export_button.config(text="🚀 Starting...", state="disabled")
        self.update_status("Preparing export...", "orange")
        self.progress.start()
        self.root.update_idletasks()
        
        def validate_and_start():
            try:
                # Validate output directory
                output_path = pathlib.Path(self.output_dir.get())
                if not output_path.exists():
                    try:
                        output_path.mkdir(parents=True, exist_ok=True)
                        self.root.after(0, lambda: self.log_message(f"📁 Created directory: {output_path}"))
                    except Exception as e:
                        self.root.after(0, lambda: messagebox.showerror("Error", f"Could not create directory: {e}"))
                        self.root.after(0, self._reset_export_button)
                        return
                
                self.root.after(0, lambda: self.update_status("Validating cURL command...", "orange"))
                
                # Quick validation of cURL content
                if len(self.curl_content.strip()) < 50:  # Sanity check
                    self.root.after(0, lambda: messagebox.showerror("Error", "cURL command seems too short"))
                    self.root.after(0, self._reset_export_button)
                    return
                
                self.root.after(0, lambda: self.update_status("Starting export process...", "blue"))
                self.root.after(0, lambda: self.log_message("🔧 Initializing export..."))
                
                # Start the actual export
                self.root.after(0, self.run_export)
                
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Error", f"Failed to start export: {e}"))
                self.root.after(0, self._reset_export_button)
        
        # Run validation in thread for immediate feedback
        threading.Thread(target=validate_and_start, daemon=True).start()
    
    def _reset_export_button(self):
        self.export_button.config(text="🚀 Start Export", state="normal")
        self.progress.stop()
        
    def run_export(self):
        try:
            # Create temporary file for curl content
            with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
                f.write(self.curl_content)
                curl_file = f.name
                
            try:
                # Build command
                script_path = pathlib.Path(__file__).parent / "chatgpt_takeout.py"
                
                # Create unique output directory name
                base_name = "chatgpt_export"
                output_path = pathlib.Path(self.output_dir.get()) / base_name
                counter = 1
                while output_path.exists():
                    output_path = pathlib.Path(self.output_dir.get()) / f"{base_name}_{counter}"
                    counter += 1
                
                cmd = [
                    sys.executable, str(script_path),
                    "--curl-file", curl_file,
                    "--out", str(output_path)
                ]
                
                # Add max conversations limit
                max_conv = int(self.max_conversations.get()) if self.max_conversations.get().strip() else 0
                if max_conv > 0:
                    cmd.extend(["--max-conversations", str(max_conv)])
                
                if self.create_zip.get():
                    cmd.append("--zip")
                    
                if self.include_markdown.get():
                    cmd.append("--markdown")
                    
                self.log_message(f"🚀 Starting export to: {output_path}")
                self.log_message(f"Command: {' '.join(cmd[2:])}")  # Don't show python path
                
                # Run the export script
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    universal_newlines=True
                )
                
                # Stream output
                for line in iter(process.stdout.readline, ''):
                    if line.strip():
                        self.root.after(0, self.log_message, line.strip())
                        
                process.wait()
                
                if process.returncode == 0:
                    self.root.after(0, self.log_message, "✅ Export completed successfully!")
                    
                    # Show final location
                    final_path = output_path
                    if self.create_zip.get():
                        zip_path = output_path.with_suffix('.zip')
                        if zip_path.exists():
                            final_path = zip_path
                            
                    self.root.after(0, self.log_message, f"📁 Saved to: {final_path}")
                    self.root.after(0, lambda: self.update_status(f"Export complete: {final_path}", "green"))
                    
                    # Ask if user wants to open the folder
                    self.root.after(0, self.offer_open_folder, final_path.parent)
                    
                else:
                    self.root.after(0, self.log_message, f"❌ Export failed with code {process.returncode}")
                    self.root.after(0, lambda: self.update_status("Export failed - check output above", "red"))
                    
            finally:
                # Clean up temp file
                try:
                    os.unlink(curl_file)
                except:
                    pass
                    
        except Exception as e:
            self.root.after(0, self.log_message, f"❌ Error: {e}")
            self.root.after(0, lambda: self.update_status("Export failed - check output above", "red"))
        finally:
            # Re-enable button and stop progress
            self.root.after(0, self._reset_export_button)
            
    def offer_open_folder(self, folder_path):
        result = messagebox.askyesno(
            "Export Complete", 
            f"Export completed successfully!\n\nWould you like to open the export folder?\n\n{folder_path}"
        )
        if result:
            try:
                if sys.platform == "darwin":  # macOS
                    subprocess.run(["open", str(folder_path)])
                elif sys.platform == "win32":  # Windows
                    subprocess.run(["explorer", str(folder_path)])
                else:  # Linux
                    subprocess.run(["xdg-open", str(folder_path)])
            except Exception as e:
                messagebox.showerror("Error", f"Could not open folder: {e}")

def main():
    root = tk.Tk()
    
    # Set up modern styling if available
    try:
        style = ttk.Style()
        # Use a theme that works well across platforms
        available_themes = style.theme_names()
        if "aqua" in available_themes:  # macOS
            style.theme_use("aqua")
        elif "vista" in available_themes:  # Windows
            style.theme_use("vista")
        elif "clam" in available_themes:  # Cross-platform
            style.theme_use("clam")
        else:
            style.theme_use("default")
    except:
        pass
    
    # Ensure proper window behavior
    root.resizable(True, True)
    root.minsize(800, 600)
    
    app = ChatGPTTakeoutUI(root)
    
    # Add keyboard shortcuts
    root.bind('<Control-v>', lambda e: app.paste_curl() if app.paste_button['state'] == 'normal' else None)
    root.bind('<Command-v>', lambda e: app.paste_curl() if app.paste_button['state'] == 'normal' else None)  # macOS
    root.bind('<Control-o>', lambda e: app.load_curl_file() if app.file_button['state'] == 'normal' else None)
    root.bind('<Command-o>', lambda e: app.load_curl_file() if app.file_button['state'] == 'normal' else None)  # macOS
    
    root.mainloop()

if __name__ == "__main__":
    main()
