"""
HyperOS-wcreator - fenêtre de rapport affichée après chaque compilation.

Montre la miniature réellement enregistrée dans le .face (décodée), le
résultat des contrôles et les images les plus lourdes du projet.
"""

import os

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QPixmap, QImage, QDesktopServices
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame)

from utils.facecheck import FaceReport, format_size


def _pixmap(img, size):
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    q = QImage(data, img.width, img.height, QImage.Format.Format_RGBA8888).copy()
    return QPixmap.fromImage(q).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)


class FaceReportDialog(QDialog):
    def __init__(self, report: FaceReport, heavy=None, quality_label="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rapport de compilation")
        self.report = report

        # Miniature réelle
        preview = QLabel()
        preview.setFixedSize(260, 260)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if report.preview_image is not None:
            preview.setPixmap(_pixmap(report.preview_image, 260))
        else:
            preview.setText("Miniature\nnon décodable")
        previewNote = QLabel("Miniature telle qu'enregistrée\ndans le cadran")
        previewNote.setAlignment(Qt.AlignmentFlag.AlignCenter)
        previewNote.setStyleSheet("color: palette(mid); font-size: 8.5pt;")
        left = QVBoxLayout()
        left.addWidget(preview)
        left.addWidget(previewNote)
        left.addStretch()

        # Résultat
        if not report.ok:
            status, color = "❌ Cadran non conforme : ne pas l'installer", "#E53935"
        elif report.warnings:
            status, color = "⚠️ Cadran valide, avec des remarques", "#F9A825"
        else:
            status, color = "✅ Cadran valide", "#43A047"
        title = QLabel(status)
        title.setStyleSheet(f"font-size: 13pt; font-weight: 600; color: {color};")

        def ok(cond):
            return "✅" if cond else "❌"

        w, h = report.preview_size
        lines = [
            f"<b>Nom :</b> {report.name or '—'}",
            f"<b>Identifiant :</b> {report.face_id} {ok(report.face_id.isdigit() and 1 <= len(report.face_id) <= 12)}",
            f"<b>Miniature :</b> {w}×{h}, {format_size(report.preview_bytes)}"
            + (f" (qualité {quality_label})" if quality_label else ""),
            f"<b>Taille totale :</b> {format_size(report.size)}",
        ]
        info = QLabel("<br>".join(lines))
        info.setTextFormat(Qt.TextFormat.RichText)

        right = QVBoxLayout()
        right.addWidget(title)
        right.addWidget(info)

        if report.errors or report.warnings:
            msgs = [f"❌ {e}" for e in report.errors] + [f"⚠️ {m}" for m in report.warnings]
            box = QLabel("<br>".join(msgs))
            box.setWordWrap(True)
            box.setTextFormat(Qt.TextFormat.RichText)
            right.addWidget(self._separator())
            right.addWidget(box)

        if heavy:
            right.addWidget(self._separator())
            hv = QLabel("<b>Images les plus lourdes</b> (poids estimé une fois compressées) :<br>" +
                        "<br>".join(f"• {name} — {s[0]}×{s[1]} — ~{format_size(size)}" for size, name, s in heavy) +
                        "<br><span style='color: gray;'>Les photos et dégradés se compressent mal ; "
                        "les aplats de couleur prennent très peu de place.</span>")
            hv.setWordWrap(True)
            hv.setTextFormat(Qt.TextFormat.RichText)
            right.addWidget(hv)
        right.addStretch()

        body = QHBoxLayout()
        body.addLayout(left)
        body.addSpacing(16)
        body.addLayout(right, 1)

        openBtn = QPushButton("Ouvrir le dossier")
        openBtn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(report.path))))
        closeBtn = QPushButton("OK")
        closeBtn.setDefault(True)
        closeBtn.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(QLabel(f"<span style='color: gray;'>{report.path}</span>"), 1)
        buttons.addWidget(openBtn)
        buttons.addWidget(closeBtn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addLayout(body)
        layout.addLayout(buttons)
        self.resize(760, 360)

    @staticmethod
    def _separator():
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: palette(mid);")
        return line
