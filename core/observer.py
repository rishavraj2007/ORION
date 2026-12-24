
from pywinauto import Desktop


class DesktopObserver:

    def __init__(self):
        self.pending_click = None

    # Find an open application by its window title
    def find_window(self, app_name):
        windows = Desktop(backend="uia").windows()

        for window in windows:
            try:
                title = window.window_text()

                if app_name.lower() in title.lower() and title.strip():
                    return window

            except Exception:
                continue

        return None

    # Inspect an application's visible interface
    def inspect_application(self, app_name):
        window = self.find_window(app_name)

        if window is None:
            return f"Could not find an open window matching '{app_name}'."

        try:
            controls = window.descendants()

            results = [
                f"APPLICATION: {window.window_text()}",
                "",
                "DISCOVERED INTERFACE ELEMENTS:"
            ]

            count = 0

            for control in controls:
                if count >= 40:
                    results.append("More elements omitted.")
                    break

                info = control.element_info
                control_type = info.control_type

                # Skip editable fields to avoid reading private text
                if control_type == "Edit":
                    continue

                name = info.name or "Unnamed control"
                results.append(f"- {control_type}: {name}")
                count += 1

            return "\n".join(results)

        except Exception as error:
            return f"Inspection failed: {error}"

    # Get basic information about an application's window
    def get_window_information(self, app_name):
        window = self.find_window(app_name)

        if window is None:
            return f"Could not find an open window matching '{app_name}'."

        try:
            return (
                f"Window title: {window.window_text()}\n"
                f"Window handle: {window.handle}\n"
                f"Window class: {window.class_name()}"
            )

        except Exception as error:
            return f"Could not retrieve window information: {error}"

    # Find a named button or menu item without clicking it
    def prepare_click(self, app_name, control_name):
        window = self.find_window(app_name)

        if window is None:
            return f"Application '{app_name}' was not found."

        matches = []

        try:
            for control in window.descendants():
                info = control.element_info

                if (
                    (info.name or "").strip().lower() == control_name.lower()
                    and info.control_type in ["Button", "MenuItem"]
                ):
                    matches.append(control)

            if not matches:
                return (
                    f"No matching button or menu item named "
                    f"'{control_name}' was found."
                )

            if len(matches) > 1:
                return (
                    f"Multiple controls named '{control_name}' found. "
                    "No action taken."
                )

            control = matches[0]

            if not control.is_enabled():
                return f"'{control_name}' is disabled. No action taken."

            self.pending_click = control

            return (
                f"Found: {control_name}\n"
                f"Application: {window.window_text()}\n"
                "Ready to click. Type 'confirm click' to proceed."
            )

        except Exception as error:
            self.pending_click = None
            return f"Could not prepare click: {error}"

    # Execute the previously prepared click
    def confirm_click(self):
        if self.pending_click is None:
            return "No pending click. Prepare a click first."

        control = self.pending_click
        self.pending_click = None

        try:
            control.click_input()
            return "Click action completed successfully."

        except Exception as error:
            return f"Click failed: {error}"
