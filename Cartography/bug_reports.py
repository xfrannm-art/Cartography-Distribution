import json
import os
from pathlib import Path
import sys
import traceback
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox as QtMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)
from ui_localization import (
    LocalizedComboBox as QComboBox,
    LocalizedDialog as QDialog,
    LocalizedFormLayout as QFormLayout,
    LocalizedLabel as QLabel,
    LocalizedLineEdit as QLineEdit,
    LocalizedPushButton as QPushButton,
    LocalizedTextEdit as QTextEdit,
    translate_ui_text,
)


BUG_REPORT_ENDPOINT = (
    "https://cartography-bug-report.cartography.workers.dev/report"
)
def report_endpoint():
    return os.environ.get(
        "CARTOGRAPHY_BUG_REPORT_ENDPOINT",
        BUG_REPORT_ENDPOINT,
    ).strip()


def community_submission_endpoint():
    configured = os.environ.get("CARTOGRAPHY_COMMUNITY_SUBMISSION_ENDPOINT")
    if configured is not None:
        return configured.strip()
    endpoint = report_endpoint()
    if endpoint.endswith("/report"):
        return endpoint[:-len("/report")] + "/community-submission"
    return ""


def _validate_endpoint(endpoint):
    parts = urlsplit(endpoint)
    if (
        parts.scheme != "https"
        or not parts.netloc
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise ValueError("The secure bug-report endpoint is not configured.")


def _current_mod_name(parent):
    widget = parent
    while widget is not None:
        entry = getattr(widget, "current_entry", None)
        if isinstance(entry, dict) and entry.get("mod_name"):
            return str(entry["mod_name"])
        parent_widget = getattr(widget, "parentWidget", None)
        widget = parent_widget() if callable(parent_widget) else None
    return ""


def _available_mod_entries(parent):
    widget = parent
    while widget is not None:
        entries = getattr(widget, "map_entries", None)
        if isinstance(entries, (list, tuple)):
            return entries
        parent_widget = getattr(widget, "parentWidget", None)
        widget = parent_widget() if callable(parent_widget) else None
    return ()


def _mod_options(entries):
    options = []
    seen_mods = set()
    for entry in entries or ():
        if not isinstance(entry, dict):
            continue
        mod_name = entry.get("mod_name")
        if not isinstance(mod_name, str) or not mod_name.strip():
            continue
        mod_name = mod_name.strip()
        identity = mod_name.casefold()
        if identity in seen_mods:
            continue
        seen_mods.add(identity)

        display_name = entry.get("display_name") or entry.get("map_name")
        if not isinstance(display_name, str) or not display_name.strip():
            display_name = mod_name
        display_name = display_name.strip()
        label = (
            f"{display_name} ({mod_name})"
            if display_name.casefold() != mod_name.casefold()
            else mod_name
        )
        options.append((label, mod_name))
    return options


def _automatic_error_context(title, text):
    parts = [
        f"Diálogo de error: {translate_ui_text(str(title))}",
        translate_ui_text(str(text)),
    ]
    exception_trace = traceback.format_exc()
    if exception_trace.strip() != "NoneType: None":
        parts.append(
            "Detalles de la excepción (revísalos antes de enviar):\n"
            + exception_trace[-12000:]
        )
    return "\n\n".join(part for part in parts if part.strip())


class BugReportWorker(QThread):
    submitted = Signal(str, str)
    failed = Signal(str)

    def __init__(self, endpoint, report, parent=None):
        super().__init__(parent)
        self.endpoint = endpoint
        self.report = dict(report)

    def run(self):
        try:
            _validate_endpoint(self.endpoint)
            payload = dict(self.report)
            payload["app_version"] = (
                Path(sys.executable).stem
                if getattr(sys, "frozen", False)
                else "source"
            )
            encoded_payload = json.dumps(payload).encode("utf-8")
            request = Request(
                self.endpoint,
                data=encoded_payload,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "User-Agent": "Cartography-Bug-Reporter",
                },
                method="POST",
            )
            with urlopen(request, timeout=30) as response:
                response_body = response.read(1_000_001)
            if len(response_body) > 1_000_000:
                raise ValueError(
                    "The bug-report service returned an oversized response."
                )
            result = json.loads(response_body.decode("utf-8"))
            report_id = result.get("report_id") if isinstance(result, dict) else None
            if not isinstance(report_id, str) or not report_id.strip():
                raise ValueError(
                    "The bug-report service returned an invalid reference ID."
                )
            attachment_errors = result.get("attachment_errors", [])
            if not isinstance(attachment_errors, list):
                attachment_errors = []
            self.submitted.emit(report_id, ", ".join(
                str(name) for name in attachment_errors
            ))
        except HTTPError as error:
            try:
                details = error.read(2048).decode("utf-8", "replace").strip()
            except OSError:
                details = ""
            message = f"Bug-report service returned HTTP {error.code}."
            if details:
                message += f" {details}"
            self.failed.emit(message)
        except (URLError, OSError, TimeoutError, ValueError) as error:
            self.failed.emit(str(error))


class ReportBugDialog(QDialog):
    def __init__(
        self,
        parent=None,
        initial_title="",
        initial_description="",
        affected_mod="",
        available_mods=(),
        endpoint=None,
    ):
        super().__init__(parent)
        self.endpoint = report_endpoint() if endpoint is None else endpoint.strip()
        self.worker = None
        self.setWindowTitle("Report bug")
        self.setModal(True)
        self.resize(620, 470)

        layout = QVBoxLayout(self)
        introduction = QLabel(
            "Describe what happened. Reports are sent to Cartography's private "
            "bug tracker only after you submit them; there is no report history "
            "in the app."
        )
        introduction.setWordWrap(True)
        layout.addWidget(introduction)

        form = QFormLayout()
        self.title_edit = QLineEdit(initial_title)
        self.title_edit.setProperty("preserveText", True)
        self.title_edit.setObjectName("bugReportTitle")
        self.title_edit.setMaxLength(160)
        self.title_edit.setPlaceholderText("Short summary of the problem")
        form.addRow("Error title", self.title_edit)

        self.description_edit = QTextEdit()
        self.description_edit.setObjectName("bugReportDescription")
        self.description_edit.setPlaceholderText(
            "What were you doing, and what did you expect to happen?"
        )
        self.description_edit.setPlainText(initial_description)
        self.description_edit.setMinimumHeight(140)
        form.addRow("Description", self.description_edit)

        self.affected_mod_combo = QComboBox()
        self.affected_mod_combo.setProperty("preserveItemText", True)
        self.affected_mod_combo.setObjectName("bugReportAffectedMod")
        self.affected_mod_combo.addItem(
            translate_ui_text("No affected mod selected"),
            "",
        )
        for label, mod_name in _mod_options(available_mods):
            self.affected_mod_combo.addItem(label, mod_name)
        selected_mod_index = self.affected_mod_combo.findData(affected_mod)
        if selected_mod_index >= 0:
            self.affected_mod_combo.setCurrentIndex(selected_mod_index)
        form.addRow("Affected mod (recommended)", self.affected_mod_combo)
        layout.addLayout(form)

        self.status_label = QLabel()
        self.status_label.setObjectName("bugReportStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        self.submit_button = QPushButton("Submit report")
        self.submit_button.setObjectName("submitBugReport")
        self.submit_button.setProperty("class", "primary")
        self.submit_button.clicked.connect(self.submit_report)
        self.submit_button.setEnabled(bool(self.endpoint))
        footer.addWidget(self.submit_button)
        layout.addLayout(footer)

        if not self.endpoint:
            self.status_label.setText(
                "The secure reporting service has not been deployed yet. "
                "The report form is unavailable until it is configured."
            )

    def submit_report(self):
        title = self.title_edit.text().strip()
        description = self.description_edit.toPlainText().strip()
        if len(title) < 3:
            self.status_label.setText("Enter an error title with at least 3 characters.")
            self.title_edit.setFocus()
            return
        if len(description) < 5:
            self.status_label.setText(
                "Describe what happened in at least 5 characters."
            )
            self.description_edit.setFocus()
            return
        if len(description) > 20000:
            self.status_label.setText(
                "The description must be no longer than 20000 characters."
            )
            self.description_edit.setFocus()
            return
        if not self.endpoint:
            self.status_label.setText(
                "The secure reporting service has not been configured."
            )
            return

        report = {
            "title": title,
            "description": description,
            "affected_mod": self.affected_mod_combo.currentData() or "",
            "error_context": "",
        }
        self.status_label.setText("Submitting report...")
        self.submit_button.setEnabled(False)
        self.cancel_button.setEnabled(False)
        self.worker = BugReportWorker(
            self.endpoint,
            report,
            self,
        )
        self.worker.submitted.connect(self._on_submitted)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_submitted(self, report_id, attachment_errors):
        if attachment_errors:
            self.status_label.setText(
                f"Report received. Reference ID: {report_id}. "
                f"These attachments could not be uploaded: {attachment_errors}"
            )
        else:
            self.status_label.setText(
                f"Report received. Reference ID: {report_id}."
            )
        self.submit_button.setEnabled(False)
        self.cancel_button.setEnabled(True)

    def _on_failed(self, message):
        self.status_label.setText(f"Could not submit report: {message}")
        self.submit_button.setEnabled(bool(self.endpoint))
        self.cancel_button.setEnabled(True)

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)


def _show_reportable_message(parent, title, text, icon, args, kwargs):
    buttons = kwargs.pop(
        "buttons",
        args[0] if args else QtMessageBox.StandardButton.Ok,
    )
    default_button = kwargs.pop(
        "defaultButton",
        args[1] if len(args) > 1 else QtMessageBox.StandardButton.NoButton,
    )
    title = translate_ui_text(title)
    text = translate_ui_text(str(text))
    message = QtMessageBox(icon, title, text, buttons, parent)
    for button in message.buttons():
        button.setText(translate_ui_text(button.text()))
    if default_button != QtMessageBox.StandardButton.NoButton:
        message.setDefaultButton(default_button)
    report_button = message.addButton(
        translate_ui_text("Report bug"),
        QtMessageBox.ButtonRole.ActionRole,
    )
    report_button.setObjectName("reportBugFromError")
    report_button.setAccessibleName(translate_ui_text("Report this error"))
    message.exec()
    if message.clickedButton() is report_button:
        dialog = ReportBugDialog(
            parent,
            initial_title=str(title)[:160],
            initial_description=_automatic_error_context(title, text),
            affected_mod=_current_mod_name(parent),
            available_mods=_available_mod_entries(parent),
        )
        dialog.exec()
        return QtMessageBox.StandardButton.NoButton
    return message.standardButton(message.clickedButton())


class ReportableMessageBox(QtMessageBox):
    def setWindowTitle(self, title):
        return super().setWindowTitle(translate_ui_text(title))

    def setText(self, text):
        return super().setText(translate_ui_text(str(text)))

    def addButton(self, button, *args):
        if isinstance(button, str):
            button = translate_ui_text(button)
        return super().addButton(button, *args)

    @staticmethod
    def critical(parent, title, text, *args, **kwargs):
        return _show_reportable_message(
            parent,
            title,
            text,
            QtMessageBox.Icon.Critical,
            args,
            kwargs,
        )

    @staticmethod
    def warning(parent, title, text, *args, **kwargs):
        return _show_reportable_message(
            parent,
            title,
            text,
            QtMessageBox.Icon.Warning,
            args,
            kwargs,
        )

    @staticmethod
    def information(parent, title, text, *args, **kwargs):
        return _show_standard_message(
            parent,
            title,
            text,
            QtMessageBox.Icon.Information,
            args,
            kwargs,
        )

    @staticmethod
    def question(parent, title, text, *args, **kwargs):
        return _show_standard_message(
            parent,
            title,
            text,
            QtMessageBox.Icon.Question,
            args,
            kwargs,
        )


def _show_standard_message(parent, title, text, icon, args, kwargs):
    buttons = kwargs.pop(
        "buttons",
        args[0] if args else QtMessageBox.StandardButton.Ok,
    )
    default_button = kwargs.pop(
        "defaultButton",
        args[1] if len(args) > 1 else QtMessageBox.StandardButton.NoButton,
    )
    message = QtMessageBox(
        icon,
        translate_ui_text(title),
        translate_ui_text(str(text)),
        buttons,
        parent,
    )
    for button in message.buttons():
        button.setText(translate_ui_text(button.text()))
    if default_button != QtMessageBox.StandardButton.NoButton:
        message.setDefaultButton(default_button)
    message.exec()
    return message.standardButton(message.clickedButton())
