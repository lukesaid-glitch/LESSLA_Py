import sys
import os
import csv
import subprocess
import numpy as np
import shutil
import math
from PySide6.QtGui import QMovie
import pandas as pd
from scipy.optimize import least_squares
import geopandas as gpd
import xarray as xr

from openpyxl import load_workbook
from openpyxl.styles import Font, Alignment

from matplotlib.backends.backend_agg import FigureCanvasAgg

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QLabel, QPushButton,
    QVBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QDialog, QFormLayout, QComboBox, QDateEdit,
    QDialogButtonBox, QMessageBox, QGraphicsOpacityEffect, QLineEdit, QListWidget,
    QListWidgetItem
)

from PySide6.QtWidgets import QFileDialog
from PySide6.QtCore import Qt, QSignalBlocker

from PySide6.QtGui import QColor, QAction
from PySide6.QtWidgets import QCheckBox, QWidget, QHBoxLayout, QMenu
from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QDate
from PySide6.QtGui import QIcon, QPixmap

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure


from recompute import recompute_event
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

download_folder = BASE_DIR / "newdata"
data_folder = BASE_DIR / "data"
OUTPUT_FOLDER = BASE_DIR / "output_1"

def resource_path(relative_path):
    try:        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

LOGO_PATH= resource_path("logo.png")


class SplashScreen(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.setFixedSize(600, 400)

        self.setStyleSheet("background-color: white;")

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)

        self.logo_label = QLabel()
        pixmap = QPixmap(LOGO_PATH).scaled(
            220, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.logo_label.setPixmap(pixmap)
        self.logo_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.logo_label)

        self.logo_opacity = QGraphicsOpacityEffect()
        self.logo_opacity.setOpacity(0.0)
        self.logo_label.setGraphicsEffect(self.logo_opacity)

        self.logo_anim = QPropertyAnimation(
            self.logo_opacity, b"opacity"
        )
        self.logo_anim.setDuration(2200)
        self.logo_anim.setStartValue(0.0)
        self.logo_anim.setEndValue(1.0)
        self.logo_anim.start()

        QTimer.singleShot(3000, self.finish)

    def finish(self):
        self.main = MainWindow()
        self.main.show()
        self.close()

from PySide6.QtCore import QThread, Signal




class WorkerThread(QThread):
    finished = Signal()
    error = Signal(str)

    def __init__(self, date, station):
        super().__init__()
        self.date = date
        self.station = station

    def run(self):
        try:
            process_script = Path(__file__).resolve().parent / "Process_new.py"

            subprocess.run(
                [
                    sys.executable,
                    str(process_script),
                    "--station", self.station,
                    "--date", self.date
                ],
                check=True
            )
        except Exception as e:
            self.error.emit(str(e))
            return

        self.finished.emit()

class LEMSAWorker(QThread):

    finished = Signal(str, str)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, date, target_time, threshold):
        super().__init__()

        self.date = date
        self.target_time = target_time
        self.threshold = threshold

    def run(self):

        try:
            plot_path, excel_path = self.run_lemsa()

            self.finished.emit(
                str(plot_path),
                str(excel_path)
            )

        except Exception as e:

            import traceback
            traceback.print_exc()

            self.error.emit(str(e))


    def run_lemsa(self):



        DATE = self.date
        TARGET_TIME = self.target_time
        TIME_TOLERANCE = self.threshold



        STATIONS = {
            "XLND": (36.032335, 14.22011),
            "WDD":  (35.8373, 14.5242),
            "QALA": (36.0356, 14.3114),
            "MSDA": (35.901233, 14.483952),
            "HQIM": (35.8276, 14.4427),
            "CBH9": (36.0140, 14.3314),
            "MELT": (35.9747, 14.3427),
            "UMGC": (36.0341, 14.2649),
            "XROB": (35.8432, 14.5675),
        }

        STATION_COLOURS = {
            "XLND": "tab:blue",
            "WDD":  "tab:orange",
            "QALA": "tab:green",
            "MSDA": "tab:red",
            "HQIM": "tab:purple",
            "CBH9": "tab:brown",
            "MELT": "tab:pink",
            "UMGC": "tab:olive",
            "XROB": "tab:cyan",
        }



        target_seconds = self.time_to_seconds(TARGET_TIME)

        self.progress.emit(
            f"Searching catalogues for {DATE} {TARGET_TIME} UTC..."
        )



        date_folder = OUTPUT_FOLDER / DATE

        if not date_folder.exists():


            date_folders = [
                p for p in OUTPUT_FOLDER.iterdir()
                if p.is_dir()
                and p.name.startswith(DATE + "_")
            ]

        else:
            date_folders = [date_folder]

        if not date_folders:

            raise RuntimeError(
                f"No output_1 folders found for {DATE}."
            )


        observations = []

        for station, (station_lat, station_lon) in STATIONS.items():

            self.progress.emit(
                f"Searching {station}..."
            )

            matching_folders = [
                p for p in date_folders
                if p.name.endswith("_" + station)
            ]

            if not matching_folders:
                continue

            station_folder = matching_folders[0]

            # Find catalogue recursively
            csv_files = list(
                station_folder.rglob("*.csv")
            )

            catalogue_files = [
                p for p in csv_files
                if "catalog" in p.name.lower()
            ]

            if not catalogue_files:
                continue

            # Prefer true event catalogue
            true_catalogues = [
                p for p in catalogue_files
                if "true" in str(p).lower()
                and "event" in str(p).lower()
            ]

            if true_catalogues:
                csv_path = true_catalogues[0]
            else:
                csv_path = catalogue_files[0]

            try:
                df = pd.read_csv(csv_path)
            except Exception as e:
                print(
                    f"[WARNING] Could not read {csv_path}: {e}"
                )
                continue

            if df.empty:
                continue

            if "origin" not in df.columns:
                continue

            # Convert origin to numeric
            df["origin"] = pd.to_numeric(
                df["origin"],
                errors="coerce"
            )

            df = df.dropna(subset=["origin"])

            if df.empty:
                continue

            # Difference from requested time
            df["_time_difference"] = (
                (df["origin"] - target_seconds).abs()
            )

            idx = df["_time_difference"].idxmin()

            event = df.loc[idx]

            time_difference = float(
                event["_time_difference"]
            )



            if time_difference > TIME_TOLERANCE:

                self.progress.emit(
                    f"{station}: no event within threshold"
                )

                continue



            event_data = event.drop(
                labels=["_time_difference"]
            ).to_dict()

            event_data["station"] = station
            event_data["time_difference"] = time_difference
            event_data["csv_file"] = str(csv_path)

            event_data["station_lat"] = station_lat
            event_data["station_lon"] = station_lon

            observations.append(event_data)

            self.progress.emit(
                f"{station}: matched event "
                f"{self.seconds_to_time(float(event['origin']))}"
            )

        if not observations:

            raise RuntimeError(
                "No station events were found within the "
                "specified time threshold."
            )



        obs = pd.DataFrame(observations)

        obs["origin"] = pd.to_numeric(
            obs["origin"],
            errors="coerce"
        )

        obs = obs.sort_values("origin")



        average_origin = obs["origin"].mean()

        average_origin_time = self.seconds_to_time(
            average_origin
        )


        for col in [
            "latitude",
            "longitude",
            "distance_km",
            "azimuth"
        ]:

            if col in obs.columns:
                obs[col] = pd.to_numeric(
                    obs[col],
                    errors="coerce"
                )


        obs = obs.dropna(
            subset=[
                "distance_km",
                "azimuth"
            ]
        )

        if len(obs) < 2:

            raise RuntimeError(
                "At least two stations with valid location, "
                "distance and azimuth information are required."
            )


        self.progress.emit(
            "Calculating best-fit epicentre..."
        )

        epic_lat, epic_lon = self.fit_epicentre(
            obs
        )



        fitted_distances = []

        residuals = []

        for _, row in obs.iterrows():

            d = self.haversine(
                epic_lat,
                epic_lon,
                row["station_lat"],
                row["station_lon"]
            )

            fitted_distances.append(d)

            residuals.append(
                row["distance_km"] - d
            )

        obs["fitted_distance_km"] = fitted_distances
        obs["distance_residual_km"] = residuals

        rms_residual = float(
            np.sqrt(
                np.mean(
                    np.square(residuals)
                )
            )
        )



        lemsa_folder = (
            OUTPUT_FOLDER /
            "LEMSA" /
            DATE
        )

        lemsa_folder.mkdir(
            parents=True,
            exist_ok=True
        )

        safe_time = TARGET_TIME.replace(":", "")

        plot_path = (
            lemsa_folder /
            f"event_comparison_{DATE}_{safe_time}.png"
        )

        excel_path = (
            lemsa_folder /
            f"event_station_parameters_{DATE}_{safe_time}.xlsx"
        )



        self.progress.emit(
            "Writing Excel results..."
        )

        summary = pd.DataFrame([
            {
                "Date": DATE,
                "Requested UTC time": TARGET_TIME,
                "Average origin UTC": average_origin_time,
                "Average origin seconds": average_origin,
                "Stations used": len(obs),
                "Best-fit latitude": epic_lat,
                "Best-fit longitude": epic_lon,
                "Distance RMS residual (km)": rms_residual,
            }
        ])

        with pd.ExcelWriter(
            excel_path,
            engine="openpyxl"
        ) as writer:

            obs.to_excel(
                writer,
                sheet_name="Station Observations",
                index=False
            )

            summary.to_excel(
                writer,
                sheet_name="Event Summary",
                index=False,
                startrow=1
            )



        wb = load_workbook(excel_path)

        for ws in wb.worksheets:

            ws.freeze_panes = "A2"

            for cell in ws[1]:

                cell.font = Font(
                    bold=True
                )

                cell.alignment = Alignment(
                    horizontal="center"
                )

            for column in ws.columns:

                max_length = 0

                column_letter = column[0].column_letter

                for cell in column:

                    try:
                        length = len(
                            str(cell.value)
                        )

                        max_length = max(
                            max_length,
                            length
                        )

                    except Exception:
                        pass

                ws.column_dimensions[
                    column_letter
                ].width = min(
                    max_length + 2,
                    40
                )

        # Event Summary title
        ws = wb["Event Summary"]

        ws["A1"] = "LEMSA Event Summary"
        ws["A1"].font = Font(
            bold=True,
            size=14
        )

        ws["A1"].alignment = Alignment(
            horizontal="center"
        )

        ws.merge_cells("A1:H1")

        wb.save(excel_path)



        self.progress.emit(
            "Generating LEMSA map..."
        )

        self.create_map(
            obs,
            epic_lat,
            epic_lon,
            average_origin_time,
            rms_residual,
            plot_path,
            STATION_COLOURS
        )

        self.progress.emit(
            "LEMSA analysis complete."
        )

        return plot_path, excel_path


    @staticmethod
    def time_to_seconds(time_string):

        h, m, s = time_string.split(":")

        return (
            int(h) * 3600 +
            int(m) * 60 +
            float(s)
        )

    @staticmethod
    def seconds_to_time(seconds):

        seconds = float(seconds)

        h = int(seconds // 3600)

        m = int(
            (seconds % 3600) // 60
        )

        s = seconds % 60

        return (
            f"{h:02d}:"
            f"{m:02d}:"
            f"{s:06.3f}"
        )



    @staticmethod
    def haversine(
        lat1,
        lon1,
        lat2,
        lon2
    ):

        R = 6371.0

        lat1 = np.radians(lat1)
        lat2 = np.radians(lat2)

        dlat = np.radians(
            lat2 - lat1
        )

        dlon = np.radians(
            lon2 - lon1
        )

        a = (
            np.sin(dlat / 2) ** 2
            +
            np.cos(lat1)
            *
            np.cos(lat2)
            *
            np.sin(dlon / 2) ** 2
        )

        return (
            2 *
            R *
            np.arcsin(
                np.sqrt(a)
            )
        )



    def fit_epicentre(self, obs):

        mean_lat = np.mean(
            [
                row["station_lat"]
                for _, row in obs.iterrows()
            ]
        )

        km_per_deg_lat = 111.32

        km_per_deg_lon = (
                111.32 *
                np.cos(
                    np.deg2rad(mean_lat)
                )
        )

        def station_xy(row):
            lat = row["station_lat"]
            lon = row["station_lon"]

            x = lon * km_per_deg_lon
            y = lat * km_per_deg_lat

            return x, y

        def distance_residuals(epicentre):
            epic_x, epic_y = epicentre

            residual = []

            for _, row in obs.iterrows():
                sx, sy = station_xy(row)

                observed_distance = float(
                    row["distance_km"]
                )

                calculated_distance = np.sqrt(
                    (epic_x - sx) ** 2 +
                    (epic_y - sy) ** 2
                )

                residual.append(
                    calculated_distance -
                    observed_distance
                )

            return residual

        initial_x = np.mean(
            [
                station_xy(row)[0]
                for _, row in obs.iterrows()
            ]
        )

        initial_y = np.mean(
            [
                station_xy(row)[1]
                for _, row in obs.iterrows()
            ]
        )

        result = least_squares(
            distance_residuals,
            [
                initial_x,
                initial_y
            ]
        )

        epic_x, epic_y = result.x

        epic_lon = (
                epic_x /
                km_per_deg_lon
        )

        epic_lat = (
                epic_y /
                km_per_deg_lat
        )

        return epic_lat, epic_lon



    def create_map(
        self,
        obs,
        epic_lat,
        epic_lon,
        average_origin_time,
        rms_residual,
        plot_path,
        station_colours
    ):


        gebco_path = (
            BASE_DIR /
            "GEBCO_19_Aug_2026_51c7a8938668" /
            "gebco_2026_sub_ice_n38.0_s32.0_w12.0_e17.0.nc"
        )

        fig = Figure(
            figsize=(10, 9)
        )

        canvas = FigureCanvasAgg(fig)

        ax = fig.add_subplot(111)



        all_lats = list(
            obs["station_lat"]
        ) + list(
            obs["latitude"]
        ) + [epic_lat]

        all_lons = list(
            obs["station_lon"]
        ) + list(
            obs["longitude"]
        ) + [epic_lon]

        lat_margin = 0.4
        lon_margin = 0.5

        ax.set_xlim(
            min(all_lons) - lon_margin,
            max(all_lons) + lon_margin
        )

        ax.set_ylim(
            min(all_lats) - lat_margin,
            max(all_lats) + lat_margin
        )



        if gebco_path.exists():

            try:

                ds = xr.open_dataset(
                    gebco_path
                )

                lon_min, lon_max = ax.get_xlim()
                lat_min, lat_max = ax.get_ylim()

                sub = ds.sel(
                    lon=slice(
                        lon_min,
                        lon_max
                    ),
                    lat=slice(
                        lat_min,
                        lat_max
                    )
                )

                elevation = sub[
                    "elevation"
                ]

                mesh = ax.pcolormesh(
                    sub.lon,
                    sub.lat,
                    elevation,
                    shading="auto",
                    cmap="terrain",
                    alpha=0.65
                )

                cbar = fig.colorbar(
                    mesh,
                    ax=ax,
                    orientation="vertical",
                    pad=0.02,
                    shrink=0.75
                )

                cbar.set_label(
                    "Elevation / Depth (m)"
                )

                ds.close()

            except Exception as e:

                print(
                    f"[WARNING] GEBCO failed: {e}"
                )



        try:

            world = gpd.read_file(
                "https://naturalearth.s3.amazonaws.com/"
                "10m_physical/ne_10m_coastline.zip"
            )

            world.plot(
                ax=ax,
                color="black",
                linewidth=0.7,
                zorder=5
            )

        except Exception as e:

            print(
                f"[WARNING] Coastline failed: {e}"
            )



        theta = np.linspace(
            0,
            2 * np.pi,
            300
        )

        for _, row in obs.iterrows():

            lat = row["station_lat"]
            lon = row["station_lon"]

            distance = row["distance_km"]

            lat_radius = distance / 111.32

            lon_radius = (
                distance /
                (
                    111.32 *
                    np.cos(
                        np.radians(lat)
                    )
                )
            )

            circle_lon = (
                lon +
                lon_radius *
                np.cos(theta)
            )

            circle_lat = (
                lat +
                lat_radius *
                np.sin(theta)
            )

            colour = station_colours.get(
                row["station"],
                "black"
            )

            ax.plot(
                circle_lon,
                circle_lat,
                linestyle="--",
                linewidth=1,
                color=colour,
                alpha=0.6
            )



        for _, row in obs.iterrows():

            station_lat = row["station_lat"]
            station_lon = row["station_lon"]

            azimuth = row["azimuth"]

            distance = row["distance_km"]

            # Back azimuth → convert to endpoint
            angle = np.radians(
                azimuth
            )

            dlat = (
                distance *
                np.cos(angle)
                / 111.32
            )

            dlon = (
                distance *
                np.sin(angle)
                /
                (
                    111.32 *
                    np.cos(
                        np.radians(
                            station_lat
                        )
                    )
                )
            )

            endpoint_lat = (
                station_lat + dlat
            )

            endpoint_lon = (
                station_lon + dlon
            )

            colour = station_colours.get(
                row["station"],
                "black"
            )

            ax.annotate(
                "",
                xy=(
                    endpoint_lon,
                    endpoint_lat
                ),
                xytext=(
                    station_lon,
                    station_lat
                ),
                arrowprops=dict(
                    arrowstyle="->",
                    color=colour,
                    linewidth=1.5,
                    alpha=0.8
                ),
                zorder=10
            )



        for _, row in obs.iterrows():

            station = row["station"]

            colour = station_colours.get(
                station,
                "black"
            )

            ax.scatter(
                row["station_lon"],
                row["station_lat"],
                marker="^",
                s=100,
                color=colour,
                edgecolor="black",
                zorder=15
            )

            ax.text(
                row["station_lon"],
                row["station_lat"],
                f"  {station}",
                fontsize=9,
                weight="bold",
                zorder=16
            )



        for _, row in obs.iterrows():

            colour = station_colours.get(
                row["station"],
                "black"
            )

            ax.scatter(
                row["longitude"],
                row["latitude"],
                marker="o",
                s=70,
                color=colour,
                edgecolor="white",
                linewidth=1,
                zorder=18
            )



        ax.scatter(
            epic_lon,
            epic_lat,
            color="black",
            marker="*",
            s=400,
            edgecolor="white",
            linewidth=1.5,
            zorder=20
        )

        ax.text(
            0.02,
            0.98,
            (
                "Best-fit epicentre\n"
                f"{epic_lat:.4f}°N, "
                f"{epic_lon:.4f}°E"
            ),
            transform=ax.transAxes,
            fontsize=10,
            weight="bold",
            color="black",
            ha="left",
            va="top",
            bbox=dict(
                boxstyle="round,pad=0.4",
                facecolor="white",
                edgecolor="black",
                alpha=0.9
            ),
            zorder=21
        )



        ax.set_xlabel(
            "Longitude (°E)"
        )

        ax.set_ylabel(
            "Latitude (°N)"
        )

        ax.grid(
            True,
            alpha=0.3
        )

        ax.set_title(
            "LEMSA Multi-Station Location Comparison\n"
            f"{self.date} "
            f"{average_origin_time} UTC",
            fontsize=15,
            pad=15
        )

        ax.text(
            0.02,
            0.02,
            (
                f"Stations: {len(obs)}\n"
                f"Distance RMS residual: "
                f"{rms_residual:.2f} km"
            ),
            transform=ax.transAxes,
            fontsize=10,
            bbox=dict(
                boxstyle="round,pad=0.4",
                facecolor="white",
                alpha=0.9
            )
        )

        fig.tight_layout()

        canvas.print_png(
            str(plot_path)
        )

        fig.clear()

class LEMSAResultWindow(QMainWindow):

    def __init__(self, plot_path, excel_path, parent=None):

        super().__init__(parent)

        self.setWindowTitle(
            "LEMSA - Multi-Station Result"
        )

        self.resize(1000, 800)

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)


        self.image_label = QLabel()

        self.image_label.setAlignment(
            Qt.AlignCenter
        )

        pixmap = QPixmap(
            str(plot_path)
        )

        if not pixmap.isNull():

            self.image_label.setPixmap(
                pixmap.scaled(
                    950,
                    700,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation
                )
            )

        layout.addWidget(
            self.image_label
        )



        button_layout = QHBoxLayout()

        self.open_excel_btn = QPushButton(
            "Open Excel"
        )

        self.open_folder_btn = QPushButton(
            "Open Output Folder"
        )

        self.close_btn = QPushButton(
            "Close"
        )

        button_layout.addStretch()

        button_layout.addWidget(
            self.open_excel_btn
        )

        button_layout.addWidget(
            self.open_folder_btn
        )

        button_layout.addWidget(
            self.close_btn
        )

        layout.addLayout(
            button_layout
        )

        self.open_excel_btn.clicked.connect(
            lambda: self.open_file(excel_path)
        )

        self.open_folder_btn.clicked.connect(
            lambda: self.open_file(
                os.path.dirname(
                    str(excel_path)
                )
            )
        )

        self.close_btn.clicked.connect(
            self.close
        )

    @staticmethod
    def open_file(path):

        path = os.path.abspath(path)

        if sys.platform.startswith("win"):

            os.startfile(path)

        elif sys.platform == "darwin":

            subprocess.Popen(
                ["open", path]
            )

        else:

            subprocess.Popen(
                ["xdg-open", path]
            )


class ManualDownloadThread(QThread):
    finished = Signal()
    error = Signal(str)

    def __init__(self, date, station, parent_window):
        super().__init__()
        self.date = date
        self.station = station
        self.parent_window = parent_window
    def run(self):
        try:
            self.parent_window.setup_manual_only(self.date, self.station)
        except Exception as e:
            self.error.emit(str(e))
            return
        self.finished.emit()


class LEMSADialog(QDialog):

    def __init__(self, parent=None, default_date=None):
        super().__init__(parent)

        self.setWindowTitle("LEMSA - Multi-Station Analysis")
        self.setFixedWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()


        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")

        if default_date:
            try:
                y, m, d = map(int, default_date.split("-"))
                self.date_edit.setDate(QDate(y, m, d))
            except Exception:
                self.date_edit.setDate(QDate.currentDate())
        else:
            self.date_edit.setDate(QDate.currentDate())



        from PySide6.QtWidgets import QTimeEdit, QDoubleSpinBox

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm:ss")
        self.time_edit.setTime(
            self.time_edit.time().fromString("00:00:00", "HH:mm:ss")
        )

        self.threshold_spin = QDoubleSpinBox()
        self.threshold_spin.setRange(1, 86400)
        self.threshold_spin.setDecimals(1)
        self.threshold_spin.setSingleStep(60)
        self.threshold_spin.setValue(3600)
        self.threshold_spin.setSuffix(" s")


        form.addRow("Date:", self.date_edit)
        form.addRow("UTC Time:", self.time_edit)
        form.addRow("Time threshold:", self.threshold_spin)

        layout.addLayout(form)

        # Explanation
        info = QLabel(
            "LEMSA will search the station catalogues for the event "
            "closest to the requested UTC time, provided it is within "
            "the selected threshold."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #666; padding: 8px;")
        layout.addWidget(info)



        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok |
            QDialogButtonBox.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def get_values(self):

        date = self.date_edit.date().toString("yyyy-MM-dd")

        time = self.time_edit.time().toString("HH:mm:ss")

        threshold = self.threshold_spin.value()

        return date, time, threshold


class FilterDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Filter Events")

        layout = QVBoxLayout(self)

        self.type_box = QComboBox()
        self.type_box.addItems([
            "All",
            "blast",
            "local",
            "regional",
            "teleseismic"
        ])

        self.quality_box = QComboBox()
        self.quality_box.addItems([
            "All",
            "A",
            "B",
            "C"
        ])

        layout.addWidget(QLabel("Event Type:"))
        layout.addWidget(self.type_box)

        layout.addWidget(QLabel("Quality:"))
        layout.addWidget(self.quality_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def get_filters(self):
        return (
            self.type_box.currentText(),
            self.quality_box.currentText()
        )

class FilteredEventView(QMainWindow):

    def save_to_csv(self):
        if not self.events:
            QMessageBox.warning(self, "No Data", "No events to save.")
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Export",
            "filtered_events.csv",
            "CSV Files (*.csv)"
        )

        if not file_path:
            return

        try:
            # Create export folder
            export_folder = os.path.splitext(file_path)[0]
            os.makedirs(export_folder, exist_ok=True)

            # Save CSV inside export folder
            csv_path = os.path.join(
                export_folder,
                os.path.basename(file_path)
            )

            # Collect all CSV fields
            all_keys = set()
            for ev in self.events:
                all_keys.update(ev.keys())

            fieldnames = ["date", "station"] + sorted(all_keys)

            # Write CSV
            with open(csv_path, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()

                for ev in self.events:
                    row = ev.copy()

                    folder = ev.get("source_folder", "")
                    if folder:
                        try:
                            date, station = os.path.basename(folder).split("_")
                        except ValueError:
                            date, station = "", ""
                    else:
                        date, station = "", ""

                    row["date"] = date
                    row["station"] = station

                    writer.writerow(row)

            # Copy every unique source folder
            unique_folders = sorted(
                set(event["source_folder"] for event in self.events)
            )

            copied = 0

            for folder in unique_folders:
                if not os.path.isdir(folder):
                    continue

                folder_name = os.path.basename(folder)
                destination = os.path.join(export_folder, folder_name)

                # Skip if it already exists
                if os.path.exists(destination):
                    shutil.rmtree(destination)

                shutil.copytree(folder, destination)
                copied += 1

            QMessageBox.information(
                self,
                "Export Complete",
                f"CSV and {copied} folders exported to:\n{export_folder}"
            )

        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
    def __init__(self, events):
        super().__init__()

        self.setWindowTitle("Filtered Events")
        self.resize(900, 600)

        self.events = events

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        button_layout = QHBoxLayout()

        self.save_btn = QPushButton("💾 Export")
        self.save_btn.setFixedSize(120, 30)
        self.save_btn.setStyleSheet(
            "background-color: #5cb85c; color: white; font-weight: bold;"
        )
        self.save_btn.clicked.connect(self.save_to_csv)

        button_layout.addStretch()
        button_layout.addWidget(self.save_btn)

        layout.addLayout(button_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels([
            "Date", "Station", "Start"
        ])

        self.table.setRowCount(len(events))

        def seconds_to_hms(seconds):
            try:
                seconds = float(seconds)
            except:
                return ""

            h = int(seconds // 3600)
            m = int((seconds % 3600) // 60)
            s = seconds % 60

            return f"{h:02d}:{m:02d}:{s:06.3f}"

        for row_idx, event in enumerate(events):
            folder = event["source_folder"]
            date, station = os.path.basename(folder).split("_")

            self.table.setItem(row_idx, 0, QTableWidgetItem(date))
            self.table.setItem(row_idx, 1, QTableWidgetItem(station))

            start_raw = event.get("start", "")
            start_fmt = seconds_to_hms(start_raw)

            self.table.setItem(row_idx, 2, QTableWidgetItem(start_fmt))

        self.table.cellDoubleClicked.connect(self.open_event)

        layout.addWidget(self.table)




    def open_event(self, row, column):
        event = self.events[row]
        folder = event["source_folder"]
        event_index = event.get("event_index", None)

        date, station = os.path.basename(folder).split("_")

        print(f"[DEBUG] Opening {date}_{station}, event {event_index}")

        self.day_view = DayView(date, station)
        self.day_view.show()

        if event_index is not None:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(
                300,
                lambda: self.day_view.show_event_detail(event_index, 0)
            )


class MainWindow(QMainWindow):

    def open_lemsa_dialog(self):

        # Default to the date selected/highlighted in the table
        default_date = None

        selected_rows = self.table.selectionModel().selectedRows()

        if selected_rows:

            row = selected_rows[0].row()

            date_item = self.table.item(row, 1)

            if date_item:
                default_date = date_item.text()

        dialog = LEMSADialog(
            self,
            default_date=default_date
        )

        if dialog.exec() != QDialog.Accepted:
            return

        date, target_time, threshold = dialog.get_values()

        # --------------------------------------------------
        # DISABLE BUTTON
        # --------------------------------------------------

        self.lemsa_btn.setEnabled(False)
        self.lemsa_btn.setText("Running...")

        # --------------------------------------------------
        # WORKER
        # --------------------------------------------------

        self.lemsa_worker = LEMSAWorker(
            date,
            target_time,
            threshold
        )

        self.lemsa_worker.finished.connect(
            self.lemsa_finished
        )

        self.lemsa_worker.error.connect(
            self.lemsa_failed
        )

        self.lemsa_worker.progress.connect(
            self.lemsa_progress
        )

        self.lemsa_worker.start()

    def lemsa_progress(self, message):

        print(
            f"[LEMSA] {message}"
        )

        self.lemsa_btn.setText(
            "LEMSA..."
        )

    def lemsa_finished(
        self,
        plot_path,
        excel_path
    ):

        print(
            "[LEMSA] Finished"
        )

        print(
            f"[LEMSA] Plot: {plot_path}"
        )

        print(
            f"[LEMSA] Excel: {excel_path}"
        )

        self.lemsa_btn.setEnabled(
            True
        )

        self.lemsa_btn.setText(
            "LEMSA"
        )

        # Keep worker alive until this callback finishes
        self.lemsa_result = LEMSAResultWindow(
            plot_path,
            excel_path,
            self
        )

        self.lemsa_result.show()

        QMessageBox.information(
            self,
            "LEMSA Complete",
            "Multi-station analysis completed successfully.\n\n"
            f"Plot:\n{plot_path}\n\n"
            f"Excel:\n{excel_path}"
        )

    def lemsa_failed(self, message):

        print(
            f"[LEMSA ERROR] {message}"
        )

        self.lemsa_btn.setEnabled(
            True
        )

        self.lemsa_btn.setText(
            "LEMSA"
        )

        QMessageBox.critical(
            self,
            "LEMSA Error",
            message
        )

        if hasattr(
            self,
            "lemsa_worker"
        ):
            self.lemsa_worker.deleteLater()
            self.lemsa_worker = None


    def collect_filtered_events(self, selected_type, selected_quality):
        all_events = []

        for folder in os.listdir(OUTPUT_FOLDER):
            folder_path = os.path.join(OUTPUT_FOLDER, folder)
            if not os.path.isdir(folder_path):
                continue

            report_folder = os.path.join(folder_path, "reports")
            if not os.path.exists(report_folder):
                continue

            for file in os.listdir(report_folder):
                if file.endswith(".csv"):
                    csv_path = os.path.join(report_folder, file)

                    with open(csv_path, newline="") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            event_type = row.get("Type", "").lower()

                            quality = row.get("Quality", "")
                            if quality:
                                quality = quality[0].upper()

                            type_ok = (
                                    selected_type == "All" or
                                    event_type == selected_type
                            )

                            quality_ok = (
                                    selected_quality == "All" or
                                    quality == selected_quality
                            )

                            if type_ok and quality_ok:
                                row["source_folder"] = folder_path
                                all_events.append(row)

        return all_events

    def open_filter_dialog(self):
        dialog = FilterDialog(self)

        if dialog.exec() != QDialog.Accepted:
            return

        selected_type, selected_quality = dialog.get_filters()

        events = self.collect_filtered_events(
            selected_type,
            selected_quality
        )

        self.filtered_view = FilteredEventView(events)
        self.filtered_view.show()

    def delete_selected_rows(self):
        rows_to_delete = []

        for row in range(self.table.rowCount()):
            widget = self.table.cellWidget(row, 0)
            if widget:
                checkbox = widget.findChild(QCheckBox)
                if checkbox and checkbox.isChecked():
                    rows_to_delete.append(row)

        for row in reversed(rows_to_delete):
            date_item = self.table.item(row, 1)
            station_item = self.table.item(row, 2)

            if date_item and station_item:
                folder_name = f"{date_item.text()}_{station_item.text()}"
                folder_path = os.path.join(OUTPUT_FOLDER, folder_name)

                try:
                    if os.path.exists(folder_path):
                        shutil.rmtree(folder_path)
                        print(f"Deleted: {folder_path}")
                except Exception as e:
                    print(f"Delete failed: {e}")

            self.table.removeRow(row)


    def __init__(self):
        super().__init__()

        self.setWindowTitle("LESSLA - Day Selector")
        self.resize(900, 600)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(15, 15, 15, 15)

        # --- Top bar with ReRun ---
        top_bar = QHBoxLayout()
        top_bar.addStretch()
        self.filter_btn = QPushButton("🔍 Filter")
        self.filter_btn.setFixedSize(100, 30)
        self.filter_btn.setStyleSheet(
            "background-color: #0275d8; color: white; font-weight: bold;"
        )
        self.filter_btn.clicked.connect(self.open_filter_dialog)

        top_bar.addWidget(self.filter_btn)

        self.delete_btn = QPushButton("🗑 Delete")
        self.delete_btn.setFixedSize(100, 30)
        self.delete_btn.setStyleSheet(
            "background-color: #d9534f; color: white; font-weight: bold;"
        )
        self.delete_btn.clicked.connect(self.delete_selected_rows)

        top_bar.addWidget(self.delete_btn)

        self.lemsa_btn = QPushButton("LEMSA")
        self.lemsa_btn.setFixedSize(100, 30)
        self.lemsa_btn.setStyleSheet(
            "background-color: #6f42c1; color: white; font-weight: bold;"
        )
        self.lemsa_btn.clicked.connect(self.open_lemsa_dialog)

        top_bar.addWidget(self.lemsa_btn)

        self.rerun_btn = QPushButton("NEW")
        self.rerun_btn.setFixedSize(100, 30)
        self.rerun_btn.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold;"
        )
        self.rerun_btn.clicked.connect(self.rerun_day)
        top_bar.addWidget(self.rerun_btn)

        layout.addLayout(top_bar)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["Select", "Date", "Station"])
        header = self.table.horizontalHeader()

        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)

        for i in range(1, self.table.columnCount()):
            header.setSectionResizeMode(i, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.open_day)

        layout.addWidget(self.table)

        self.load_days()

    def load_days(self):
        if not os.path.exists(OUTPUT_FOLDER):
            print(f"[WARNING] Output folder not found: {OUTPUT_FOLDER}")
            return

        folders = [
            f for f in os.listdir(OUTPUT_FOLDER)
            if os.path.isdir(os.path.join(OUTPUT_FOLDER, f))
        ]

        day_station_list = []
        for f in folders:
            try:
                date_part, station = f.split("_")
                # quick validation of date
                parts = date_part.split("-")
                if len(parts) == 3:
                    day_station_list.append((date_part, station))
            except ValueError:
                continue

        day_station_list.sort(reverse=True)

        self.table.setRowCount(len(day_station_list))
        for row, (date, station) in enumerate(day_station_list):
            checkbox = QCheckBox()
            checkbox_widget = QWidget()
            layout = QHBoxLayout(checkbox_widget)
            layout.addWidget(checkbox)
            layout.setAlignment(Qt.AlignCenter)
            layout.setContentsMargins(0, 0, 0, 0)

            self.table.setCellWidget(row, 0, checkbox_widget)

            self.table.setItem(row, 1, QTableWidgetItem(date))
            self.table.setItem(row, 2, QTableWidgetItem(station))

    def setup_manual_only(self, date_str, station_code):
        import os
        import shutil
        import datetime
        import numpy as np
        from obspy import UTCDateTime, Stream
        from obspy.clients.fdsn import Client
        from step_1_array import process_mseed_to_numpy

        base_output_folder = OUTPUT_FOLDER

        run_folder = os.path.join(base_output_folder, f"{date_str}_{station_code}")
        data_output_folder = os.path.join(run_folder, "data")
        trigger_output_folder = os.path.join(run_folder, "triggers")
        plot_output_folder = os.path.join(run_folder, "plots")
        report_output_folder = os.path.join(run_folder, "reports")

        for folder in [run_folder, data_output_folder, trigger_output_folder, plot_output_folder, report_output_folder]:
            os.makedirs(folder, exist_ok=True)

        def empty_folder(folder_path):
            if os.path.exists(folder_path):
                for f in os.listdir(folder_path):
                    fp = os.path.join(folder_path, f)
                    try:
                        if os.path.isfile(fp) or os.path.islink(fp):
                            os.unlink(fp)
                        else:
                            shutil.rmtree(fp)
                    except Exception as e:
                        print(f" Could not delete {fp}: {e}")
            else:
                os.makedirs(folder_path)

        def download_data(station, date_str):
            network = "ML" if station in ["MSDA", "XLND"] else "MN"
            if date_str.lower() == "yesterday":
                date = datetime.date.today() - datetime.timedelta(days=1)
            else:
                date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()

            empty_folder(download_folder)
            client = Client("INGV")
            channels = ["HHZ", "HHN", "HHE"]
            stream = Stream()
            starttime = UTCDateTime(date)
            endtime = starttime + 24 * 3600

            print(f" Downloading {station} ({network}) data for {date}...")
            for cha in channels:
                try:
                    tr = client.get_waveforms(network, station, "", cha, starttime, endtime)
                    stream += tr
                    path = os.path.join(download_folder, f"{station}_{cha}_{date}.mseed")
                    tr.write(path, format="MSEED")
                    print(f"  Saved {path}")
                except Exception as e:
                    print(f"  Could not download {cha}: {e}")

            if stream:
                merged_path = os.path.join(download_folder, f"{station}_ALL_{date}.mseed")
                stream.write(merged_path, format="MSEED")
                print(f" Combined all channels into {merged_path}")

            return download_folder

        mseed_folder = download_data(station_code, date_str)
        print(f"[INFO] Data folder ready: {mseed_folder}")

        print("[INFO] Running Step 1 (convert MiniSEED to NumPy arrays)...")
        arrays = process_mseed_to_numpy(mseed_folder, save=False)

        for key, arr in arrays.items():
            outpath = os.path.join(data_output_folder, f"{key}.npy")
            np.save(outpath, arr)  # DO NOT wrap or change anything
            print(f"  Saved {outpath}")


        import csv
        CSV_FIELDS = [
            "start", "p", "s", "f", "Duration", "azimuth", "distance_km",
            "latitude", "longitude", "region", "origin", "t0",
            "horizontal_max_amp", "snr", "md", "ml", "channels",
            "classification", "preliminaryType"
        ]
        csv_path = os.path.join(report_output_folder, f"true_event_catalog_{station_code}_{date_str}.csv")
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
        print(f"[INFO] Created empty CSV for manual picking: {csv_path}")

    def job_finished(self):
        print("[INFO] Job finished")

        if self.current_thread is not None:
            self.current_thread.wait()
            self.current_thread.deleteLater()
            self.current_thread = None

        self.start_next_job()

    def job_failed_continue(self, msg):
        print(msg)

        if self.current_thread is not None:
            self.current_thread.wait()
            self.current_thread.deleteLater()
            self.current_thread = None

        self.start_next_job()

    def start_next_job(self):

        print("=" * 50)
        print("ENTER start_next_job")
        print("Queue:", self.job_queue)

        # ---------------------------------------------
        # QUEUE EMPTY
        # ---------------------------------------------

        if not self.job_queue:
            print("QUEUE EMPTY")

            self.rerun_btn.setEnabled(True)
            self.rerun_btn.setText("NEW")

            self.load_days()

            return

        # ---------------------------------------------
        # GET NEXT JOB
        # ---------------------------------------------

        date, station = self.job_queue.pop(0)

        print(f"Launching: {date} / {station}")

        # ---------------------------------------------
        # CREATE THREAD
        # ---------------------------------------------

        if self.manual_only:

            print("Creating ManualDownloadThread")

            self.current_thread = ManualDownloadThread(
                date,
                station,
                self
            )

        else:

            print("Creating WorkerThread")

            self.current_thread = WorkerThread(
                date,
                station
            )

        # ---------------------------------------------
        # CONNECT SIGNALS
        # ---------------------------------------------

        self.current_thread.finished.connect(
            self.job_finished
        )

        self.current_thread.error.connect(
            self.job_failed_continue
        )

        # ---------------------------------------------
        # START
        # ---------------------------------------------

        print("Starting thread...")

        self.current_thread.start()

        print("Thread started.")

    def rerun_day(self):

        dialog = ReRunDialog(self)

        if dialog.exec() != QDialog.Accepted:
            return

        dates, stations, manual_only, is_range = dialog.get_values()

        # ---------------------------------------------
        # VALIDATION
        # ---------------------------------------------

        if not dates:
            QMessageBox.warning(
                self,
                "No dates selected",
                "Please select at least one date."
            )
            return

        if not stations:
            QMessageBox.warning(
                self,
                "No stations selected",
                "Please select at least one station."
            )
            return

        # ---------------------------------------------
        # DISABLE BUTTON
        # ---------------------------------------------

        self.rerun_btn.setEnabled(False)
        self.rerun_btn.setText("Running...")

        # ---------------------------------------------
        # CREATE JOB QUEUE
        # ---------------------------------------------

        self.job_queue = []

        for date in dates:
            for station in stations:
                self.job_queue.append(
                    (date, station)
                )

        self.manual_only = manual_only

        print("=" * 50)
        print("NEW / RERUN JOB QUEUE")
        print(self.job_queue)
        print("=" * 50)

        # ---------------------------------------------
        # START FIRST JOB
        # ---------------------------------------------

        self.start_next_job()


    def rerun_done(self, date, station):
        self.rerun_btn.setEnabled(True)
        self.rerun_btn.setText("New")
        self.load_days()
        if not hasattr(self, 'day_view') or self.day_view is None:
            self.day_view = DayView(date, station)
            self.day_view.show()

    def rerun_error(self, msg):
        self.rerun_btn.setEnabled(True)
        self.rerun_btn.setText("ReRun")
        QMessageBox.critical(self, "Processing error", msg)

    def open_day(self, row, column):
        if column == 0:
            return  # ignore checkbox clicks

        date_item = self.table.item(row, 1)
        station_item = self.table.item(row, 2)

        if date_item and station_item:
            self.day_view = DayView(date_item.text(), station_item.text())
            self.day_view.show()

class ReRunDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Download / ReRun")
        self.setFixedWidth(420)

        main_layout = QVBoxLayout(self)


        mode_layout = QHBoxLayout()

        self.single_btn = QPushButton("Day Download")
        self.range_btn = QPushButton("Range Download")

        self.single_btn.setCheckable(True)
        self.range_btn.setCheckable(True)

        self.single_btn.setChecked(True)

        self.single_btn.clicked.connect(
            self.enable_single_mode
        )

        self.range_btn.clicked.connect(
            self.enable_range_mode
        )

        mode_layout.addWidget(self.single_btn)
        mode_layout.addWidget(self.range_btn)

        main_layout.addLayout(mode_layout)


        self.form_layout = QFormLayout()


        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDate(
            QDate.currentDate().addDays(-1)
        )
        self.date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )


        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDate(
            QDate.currentDate().addDays(-7)
        )
        self.start_date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDate(
            QDate.currentDate().addDays(-1)
        )
        self.end_date_edit.setDisplayFormat(
            "yyyy-MM-dd"
        )

        self.station_list = QListWidget()

        stations = [
            "WDD",
            "MSDA",
            "XLND",
            "CBH9",
            "HQIM",
            "MELT",
            "QALA",
            "UMGC",
            "XROB"
        ]

        for station in stations:

            item = QListWidgetItem(station)

            item.setFlags(
                item.flags() |
                Qt.ItemIsUserCheckable
            )

            item.setCheckState(
                Qt.Unchecked
            )

            self.station_list.addItem(item)

        self.station_list.setFixedHeight(150)


        self.manual_check = QCheckBox(
            "Download DATA only"
        )


        self.form_layout.addRow(
            "Date:",
            self.date_edit
        )

        self.form_layout.addRow(
            "Start Date:",
            self.start_date_edit
        )

        self.form_layout.addRow(
            "End Date:",
            self.end_date_edit
        )

        self.form_layout.addRow(
            "Stations:",
            self.station_list
        )

        self.form_layout.addRow(
            "",
            self.manual_check
        )

        main_layout.addLayout(
            self.form_layout
        )


        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok |
            QDialogButtonBox.Cancel
        )

        buttons.accepted.connect(
            self.accept
        )

        buttons.rejected.connect(
            self.reject
        )

        main_layout.addWidget(
            buttons
        )


        self.enable_single_mode()



    def enable_single_mode(self):

        self.single_btn.setChecked(True)
        self.range_btn.setChecked(False)

        self.date_edit.show()

        self.start_date_edit.hide()
        self.end_date_edit.hide()

        self.form_layout.labelForField(
            self.date_edit
        ).show()

        self.form_layout.labelForField(
            self.start_date_edit
        ).hide()

        self.form_layout.labelForField(
            self.end_date_edit
        ).hide()

        self.range_mode = False

    def enable_range_mode(self):

        self.single_btn.setChecked(False)
        self.range_btn.setChecked(True)

        self.date_edit.hide()

        self.start_date_edit.show()
        self.end_date_edit.show()

        self.form_layout.labelForField(
            self.date_edit
        ).hide()

        self.form_layout.labelForField(
            self.start_date_edit
        ).show()

        self.form_layout.labelForField(
            self.end_date_edit
        ).show()

        self.range_mode = True



    def get_selected_stations(self):

        stations = []

        for i in range(
            self.station_list.count()
        ):

            item = self.station_list.item(i)

            if item.checkState() == Qt.Checked:

                stations.append(
                    item.text()
                )

        return stations



    def get_values(self):

        stations = self.get_selected_stations()

        manual_only = (
            self.manual_check.isChecked()
        )



        if self.range_mode:

            start_date = (
                self.start_date_edit.date()
            )

            end_date = (
                self.end_date_edit.date()
            )

            dates = []

            current = start_date

            while current <= end_date:

                dates.append(
                    current.toString(
                        "yyyy-MM-dd"
                    )
                )

                current = current.addDays(1)

        else:

            dates = [
                self.date_edit.date().toString(
                    "yyyy-MM-dd"
                )
            ]


        return (
            dates,
            stations,
            manual_only,
            self.range_mode
        )

class WaveformCanvas(FigureCanvas):
    def __init__(self, parent=None):
        self.fig = Figure(figsize=(6, 8))
        super().__init__(self.fig)
        self.setParent(parent)
        self.parent_view = parent

        # Dragging state
        self.dragging = None
        self.drag_line = None

        # Connect Matplotlib events
        self.mpl_connect("button_press_event", self.on_press)
        self.mpl_connect("button_release_event", self.on_release)
        self.mpl_connect("motion_notify_event", self.on_motion)

    def on_press(self, event):
        """Detect clicks near existing P/S lines or create new ones."""
        if event.xdata is None or event.inaxes is None:
            return

        ax = event.inaxes
        threshold = 0.02 * (ax.get_xlim()[1] - ax.get_xlim()[0])

        # Check P lines
        if hasattr(self.parent_view, "p_lines"):
            for line in self.parent_view.p_lines:
                x = line.get_xdata()[0]
                if abs(event.xdata - x) < threshold:
                    self.dragging = "p"
                    self.drag_line = line
                    return

        # Check S lines
        if hasattr(self.parent_view, "s_lines"):
            for line in self.parent_view.s_lines:
                x = line.get_xdata()[0]
                if abs(event.xdata - x) < threshold:
                    self.dragging = "s"
                    self.drag_line = line
                    return

        # No line nearby → create new pick
        self.parent_view.handle_pick(event.xdata)

    def on_release(self, event):

        self.dragging = None
        self.drag_line = None

    def on_motion(self, event):

        if event.xdata is None or self.dragging is None or self.drag_line is None:
            return

        # Move the line
        self.drag_line.set_xdata([event.xdata, event.xdata])
        self.parent_view.update_table_pick(self.dragging, event.xdata)
        self.draw()

    def plot_event(self, waveform, times, p_time=None, s_time=None):


        # --- Remove old lines from figure safely ---
        for attr in ["p_lines", "s_lines"]:
            if hasattr(self.parent_view, attr):
                lines = getattr(self.parent_view, attr)
                for line in lines:
                    try:
                        line.remove()
                    except Exception:
                        pass
                setattr(self.parent_view, attr, [])

        # --- Clear figure and create new axes ---
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.plot(times, waveform, linewidth=0.5)

        # --- P line ---
        if p_time is not None:
            line = ax.axvline(p_time, linestyle="--", color="blue", label="P")
            self.parent_view.p_lines = [line]

        # --- S line ---
        if s_time is not None:
            line = ax.axvline(s_time, linestyle="--", color="red", label="S")
            self.parent_view.s_lines = [line]

        ax.set_xlabel("Time (s)")
        ax.set_ylabel("Amplitude")
        if p_time is not None or s_time is not None:
            ax.legend()
        self.fig.tight_layout()
        self.draw()

from matplotlib.lines import Line2D

class DraggableVLine:
    def __init__(self, ax, x, color="blue", callback=None):
        self.ax = ax
        self.line = Line2D([x, x], ax.get_ylim(), color=color, linestyle="--", linewidth=1.5)
        self.ax.add_line(self.line)
        self.ax.figure.canvas.draw()
        self.press = None
        self.callback = callback

        self.cid_press = self.line.figure.canvas.mpl_connect("button_press_event", self.on_press)
        self.cid_release = self.line.figure.canvas.mpl_connect("button_release_event", self.on_release)
        self.cid_motion = self.line.figure.canvas.mpl_connect("motion_notify_event", self.on_motion)

    def on_press(self, event):
        if event.inaxes != self.ax:
            return
        contains, _ = self.line.contains(event)
        if contains:
            self.press = event.xdata

    def on_motion(self, event):
        if self.press is None or event.inaxes != self.ax:
            return
        x = event.xdata
        self.line.set_xdata([x, x])
        self.ax.figure.canvas.draw_idle()
        if self.callback:
            self.callback(x)

    def on_release(self, event):
        self.press = None


class DayView(QMainWindow):
    def set_quality(self, quality):

        if not hasattr(self, "current_event_row"):
            return

        row = self.current_event_row

        if "Quality" not in self.headers:
            self.headers.append("Quality")
            for r in self.rows:
                r.append("")

        col = self.headers.index("Quality")

        while len(self.rows[row]) <= col:
            self.rows[row].append("")

        self.rows[row][col] = quality

        self.write_current_csv()

        self.populate_day_table()

        self.refresh_event_detail()

    def write_current_csv(self):

        try:
            tmp = self.csv_file + ".tmp"

            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.headers)
                writer.writerows(self.rows)

            os.replace(tmp, self.csv_file)

        except PermissionError:
            QMessageBox.warning(
                self,
                "File locked",
                "CSV file is open in another program."
            )

    def recompute_after_f_pick(self):

        row = self.current_event_row

        P = float(
            self.rows[row][self.headers.index("p")]
        )

        F = float(
            self.rows[row][self.headers.index("f")]
        )

        # Duration
        duration = F - P

        if duration > 0:
            Md = 2.58 * np.log10(duration) - 1.86
        else:
            Md = np.nan

        md_col = self.headers.index("md")
        self.rows[row][md_col] = f"{Md:.2f}"

        try:
            tmp = self.csv_file + ".tmp"

            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.headers)
                writer.writerows(self.rows)

            os.replace(tmp, self.csv_file)

        except PermissionError:
            QMessageBox.warning(
                self,
                "File locked",
                "CSV file is open in another program."
            )
            return

        self.populate_day_table()

        self.show_event_detail(row, 0)

        self.update_event_plot()
    def clear_stalta_buttons(self):

        while self.stalta_layout.count():

            item = self.stalta_layout.takeAt(0)

            widget = item.widget()

            if widget:
                widget.deleteLater()

    def add_stalta_button(self, channel_name):

        btn = QPushButton(f"STA/LTA\n{channel_name}")

        btn.setFixedWidth(90)
        btn.setMinimumHeight(50)

        btn.setStyleSheet("""
            QPushButton {
                background-color: #37474F;
                color: white;
                font-weight: bold;
                border-radius: 6px;
            }

            QPushButton:hover {
                background-color: #546E7A;
            }
        """)

        btn.clicked.connect(
            lambda _, ch=channel_name: self.open_stalta_plot(ch)
        )

        self.stalta_layout.addWidget(btn)

    def open_stalta_plot(self, channel_name):

        if not hasattr(self, "current_event_row"):
            return

        row = self.current_event_row

        plots_folder = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "plots",
            "plots"
        )

        # Search dynamically
        matches = [
            f for f in os.listdir(plots_folder)
            if f.startswith(f"Event_{row}_")
               and channel_name in f
               and f.endswith("_STALTA.png")
        ]

        if not matches:
            QMessageBox.warning(
                self,
                "Missing file",
                f"STA/LTA plot not found for:\n{channel_name}"
            )
            return

        path = os.path.join(plots_folder, matches[0])

        # Create window
        win = QMainWindow(self)
        win.setWindowTitle(f"STA/LTA - {channel_name}")

        label = QLabel()
        label.setAlignment(Qt.AlignCenter)

        pixmap = QPixmap(path)

        label.setPixmap(
            pixmap.scaled(
                1400,
                900,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
        )

        win.setCentralWidget(label)

        win.resize(1400, 900)
        win.show()

        # prevent garbage collection
        if not hasattr(self, "_stalta_windows"):
            self._stalta_windows = []

        self._stalta_windows.append(win)

    def get_window_indices(self, time, event):
        t_start, t_end = self.get_shifted_window(event)

        i0 = np.searchsorted(time, t_start)
        i1 = np.searchsorted(time, t_end)

        return i0, i1

    def get_shifted_window(self, event):


        try:
            start = float(event[self.headers.index("t0")])

        except Exception:

            start = float(event[self.headers.index("start")])

        end = float(event[self.headers.index("f")])

        return (
            start + self.window_shift,
            end + self.window_shift
        )

    def get_selected_signals(self):

        selected = []

        for group, comps in self.checkboxes.items():

            for comp, cb in comps.items():
                if not cb.isChecked():
                    continue

                if group == "RAW":
                    selected.append(f"RAW_{comp}")

                elif "High-pass" in group:
                    selected.append(f"{comp}_H")

                elif "Band-pass" in group:
                    selected.append(f"{comp}_B")

                elif "Low-pass" in group:
                    selected.append(f"{comp}_L")

                elif group == "Azimuth":
                    selected.append(f"Az_{comp}")

                elif group == "Coherence":
                    selected.append(f"Coh_{comp}")

                elif group == "Incidence":
                    selected.append(f"Inc_{comp}")

        return selected

    def plot_selected_signals(self):

        if not hasattr(self, "current_event_row"):
            return

        selected = self.get_selected_signals()
        self.clear_stalta_buttons()
        if not selected:
            return

        row = self.current_event_row
        event = self.rows[row]

        data_folder = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "data"
        )

        az_folder = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "azimuth"
        )
        t_start, t_end = self.get_shifted_window(event)

        self.waveform_canvas.fig.clear()

        nplots = len(selected)


        master_ax = None

        for i, name in enumerate(selected):
            eligible_stalta = False
            if master_ax is None:
                ax = self.waveform_canvas.fig.add_subplot(
                    nplots, 1, i + 1
                )
                master_ax = ax
            else:
                ax = self.waveform_canvas.fig.add_subplot(
                    nplots, 1, i + 1,
                    sharex=master_ax
                )


            if name.startswith(("RAW", "Z_", "N_", "E_")):

                parts = name.split("_")
                if parts[0] != "RAW":
                    eligible_stalta = True

                if parts[0] == "RAW":
                    fname = f"RAW_{parts[1]}.npy"
                    path = os.path.join(data_folder, fname)
                else:
                    comp, filt = parts
                    matches = [
                        f for f in os.listdir(data_folder)
                        if f"_{comp}_{filt}.npy" in f
                    ]
                    if not matches:
                        continue
                    path = os.path.join(data_folder, matches[0])

                obj = np.load(path, allow_pickle=True).item()
                time = obj["time"]
                signal = np.asarray(obj["signal"])


            elif name.startswith(("Az", "Coh", "Inc")):

                quantity_map = {
                    "Az": "azimuth",
                    "Coh": "coherence",
                    "Inc": "incidence"
                }

                prefix, band = name.split("_")

                quantity = quantity_map[prefix]

                fname = f"event_{row + 1:03d}_{band}_polar.npy"
                path = os.path.join(az_folder, fname)

                if not os.path.exists(path):
                    continue

                obj = np.load(path, allow_pickle=True).item()
                time = obj["time"]
                signal = obj[quantity]

            else:
                continue


            mask = (time >= t_start) & (time <= t_end)

            if not np.any(mask):
                print(f"[WARNING] No data in window for {name}")
                continue

            i0 = np.searchsorted(time, t_start)
            i1 = np.searchsorted(time, t_end)

            ax.plot(time[i0:i1], signal[i0:i1], linewidth=0.5)
            if i < nplots - 1:
                ax.tick_params(axis="x", labelbottom=False, labelsize=6)
            else:
                ax.tick_params(axis="both", labelsize=6)
                ax.set_xlabel("Time (s)", fontsize=8)
            ax.set_ylabel(f"{name}\n(counts)", fontsize=8)

            ax.set_xlim(t_start, t_end)
            ax.set_ylabel(f"{name}\n(counts)", fontsize=8)

            if eligible_stalta:
                self.add_stalta_button(name)

            for phase, color in [
                ("p", "blue"),
                ("s", "red"),
                ("f", "green"),
                ("t0", "purple"),
            ]:
                self.draw_phase_line(ax, event, phase, color)

        self.waveform_canvas.fig.tight_layout()
        self.waveform_canvas.draw_idle()
        self.waveform_canvas.flush_events()

    def draw_phase_line(self, ax, event, phase, color):

        # Create storage dict on axis if it doesn't exist
        if not hasattr(ax, "_phase_lines"):
            ax._phase_lines = {}

        # Remove existing line for this phase
        if phase in ax._phase_lines:
            try:
                ax._phase_lines[phase].remove()
            except Exception:
                pass

        try:
            if phase in self.headers:
                value = event[self.headers.index(phase)]

                if value != "":
                    t = float(value)

                    line = ax.axvline(
                        t,
                        color=color,
                        linestyle="--"
                    )

                    # Store latest line
                    ax._phase_lines[phase] = line

                    return line

        except Exception:
            pass

        return None

    def save_comment(self):
        if not hasattr(self, "current_event_row"):
            return

        row = self.current_event_row
        comment_text = self.comment_input.text()

        # --- ensure Comment column exists ---
        if "Comment" not in self.headers:
            self.headers.append("Comment")
            for r in self.rows:
                r.append("")

        col = self.headers.index("Comment")

        # --- ensure row length ---
        while len(self.rows[row]) <= col:
            self.rows[row].append("")

        # --- save in memory ---
        self.rows[row][col] = comment_text

        # --- write safely to CSV ---
        try:
            tmp = self.csv_file + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.headers)
                writer.writerows(self.rows)

            os.replace(tmp, self.csv_file)

        except PermissionError:
            QMessageBox.warning(self, "File locked",
                                "CSV is open in another program.")
            return

        print(f"[COMMENT SAVED] Event {row}: {comment_text}")

    def plot_azimuth_family(self, quantity, with_waveform=False):

        row = self.current_event_row
        event = self.rows[row]

        az_folder = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "azimuth"
        )

        data_folder = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "data"
        )

        band_files = {
            "L": f"event_{row + 1:03d}_L_polar.npy",
            "B": f"event_{row + 1:03d}_B_polar.npy",
            "H": f"event_{row + 1:03d}_H_polar.npy",
        }

        self.waveform_canvas.fig.clear()

        plot_idx = 1
        master_ax = None

        if with_waveform:

            matching_files = [
                f for f in os.listdir(data_folder)
                if "_Z_H.npy" in f
            ]

            if matching_files:
                obj = np.load(os.path.join(data_folder, matching_files[0]), allow_pickle=True).item()

                time = obj["time"]
                signal = np.asarray(obj["signal"])

                # event window
                t_start, t_end = self.get_shifted_window(event)
                i0 = np.searchsorted(time, t_start)
                i1 = np.searchsorted(time, t_end)

                if master_ax is None:
                    ax = self.waveform_canvas.fig.add_subplot(4, 1, plot_idx)
                    master_ax = ax
                else:
                    ax = self.waveform_canvas.fig.add_subplot(
                        4, 1, plot_idx,
                        sharex=master_ax
                    )
                ax.plot(time[i0:i1], signal[i0:i1], linewidth=0.5)

                ax.set_ylabel("Z_H")


                handles = []
                labels = []

                for phase, color, label in [
                    ("p", "blue", "P"),
                    ("s", "red", "S"),
                    ("f", "green", "F"),
                    ("t0", "purple", "t0"),
                ]:
                    line = self.draw_phase_line(ax, event, phase, color)
                    if line:
                        handles.append(line)
                        labels.append(label)

                # only for top subplot
                if handles:
                    ax.legend(handles, labels)

                plot_idx += 1


        for band in ["L", "B", "H"]:

            path = os.path.join(az_folder, band_files[band])

            if not os.path.exists(path):
                continue

            obj = np.load(path, allow_pickle=True).item()

            time = obj["time"]
            series = obj[quantity]

            if master_ax is None:
                ax = self.waveform_canvas.fig.add_subplot(
                    4 if with_waveform else 3,
                    1,
                    plot_idx
                )
                master_ax = ax
            else:
                ax = self.waveform_canvas.fig.add_subplot(
                    4 if with_waveform else 3,
                    1,
                    plot_idx,
                    sharex=master_ax
                )

            i0, i1 = self.get_window_indices(time, event)
            ax.plot(time[i0:i1], series[i0:i1], linewidth=0.5)
            ax.set_ylabel(f"{quantity.upper()} {band}")

            handles = []
            labels = []

            for phase, color, label in [
                ("p", "blue", "P"),
                ("s", "red", "S"),
                ("f", "green", "F"),
                ("t0", "purple", "t0"),
            ]:
                line = self.draw_phase_line(ax, event, phase, color)
                if line:
                    handles.append(line)
                    labels.append(label)

            if plot_idx == 1 and handles:
                ax.legend(handles, labels)

            plot_idx += 1

        self.waveform_canvas.fig.tight_layout()
        self.waveform_canvas.draw()

    def refresh_event_detail(self):
        if not hasattr(self, "current_event_row"):
            return

        row = self.current_event_row
        selected_row_data = self.rows[row]

        with QSignalBlocker(self.detail_table):

            self.detail_table.clearContents()
            self.detail_table.setColumnCount(len(self.headers))
            self.detail_table.setHorizontalHeaderLabels(self.headers)
            self.detail_table.setRowCount(2)

        for col_idx, value in enumerate(selected_row_data):

            self.detail_table.setItem(0, col_idx, QTableWidgetItem(value))

            header = self.headers[col_idx]
            if header in ["start", "f", "p", "s"]:
                formatted = self.format_hhmm(value)
            else:
                formatted = ""

            self.detail_table.setItem(1, col_idx, QTableWidgetItem(formatted))

        self.detail_table.setVerticalHeaderLabels(["Seconds", "HH:MM"])

    def set_event_type(self, event_type):
        if not hasattr(self, "current_event_row"):
            return

        row = self.current_event_row

        if "Type" not in self.headers:
            self.headers.append("Type")
            for r in self.rows:
                r.append("")

        col = self.headers.index("Type")

        while len(self.rows[row]) <= col:
            self.rows[row].append("")

        self.rows[row][col] = event_type

        self.populate_day_table()

        try:
            tmp = self.csv_file + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.headers)
                writer.writerows(self.rows)

            os.replace(tmp, self.csv_file)

        except PermissionError:
            QMessageBox.warning(self, "File locked",
                                "CSV is open in another program.")
        self.refresh_event_detail()

    def format_hhmm(self, seconds):
        # handle None / empty / string NaN
        if seconds is None or seconds == "" or seconds == "nan":
            return "nan"

        try:
            seconds = float(seconds)
        except (TypeError, ValueError):
            return "nan"

        if math.isnan(seconds):
            return "nan"

        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)

        return f"{h:02d}:{m:02d}:{s:02d}"

    def populate_day_table(self):

        headers = ["Index", "Start", "P", "S", "S-P", "F",
                   "Duration", "distance_km", "Region",
                   "t0", "md", "ml", "Status", "Type", "Comment"]

        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.rows))

        def get_idx(name):
            return self.headers.index(name) if name in self.headers else None

        idx_start = get_idx("start")
        idx_p = get_idx("p")
        idx_s = get_idx("s")
        idx_f = get_idx("f")
        idx_dist = get_idx("distance_km")
        idx_region = get_idx("region")
        idx_t0 = get_idx("t0")
        idx_md = get_idx("md")
        idx_ml = get_idx("ml")
        idx_status = get_idx("Approval")
        idx_type = get_idx("Type")
        idx_comment = get_idx("Comment")

        for row_idx, row in enumerate(self.rows):

            def safe_get(idx):
                if idx is None or idx >= len(row):
                    return ""
                return row[idx]

            start = safe_get(idx_start)
            p = safe_get(idx_p)
            s = safe_get(idx_s)
            f = safe_get(idx_f)

            start_h = self.format_hhmm(start)
            p_h = self.format_hhmm(p)
            s_h = self.format_hhmm(s)
            f_h = self.format_hhmm(f)

            try:
                duration = float(f) - float(start)
                duration_h = self.format_hhmm(duration)
            except:
                duration_h = ""
            try:
                sp_time = float(s) - float(p)
                sp_time = f"{sp_time:.2f}"
            except:
                sp_time = ""

            dist = safe_get(idx_dist)
            region = safe_get(idx_region)
            t0 = safe_get(idx_t0)
            md = safe_get(idx_md)
            ml = safe_get(idx_ml)
            status = safe_get(idx_status)
            type = safe_get(idx_type)
            comment = safe_get(idx_comment)

            display_row = [
                str(row_idx + 1),
                start_h,
                p_h,
                s_h,
                sp_time,
                f_h,
                duration_h,
                dist,
                region,
                t0,
                md,
                ml,
                status,
                type,
                comment
            ]

            for col_idx, value in enumerate(display_row):
                item = QTableWidgetItem(str(value))

                if status == "R":
                    item.setBackground(QColor("#2b1d1d"))
                    item.setForeground(QColor("#ff6b6b"))
                elif status == "A":
                    item.setBackground(QColor("#1d2b22"))
                    item.setForeground(QColor("#69db7c"))

                self.table.setItem(row_idx, col_idx, item)  # ✅ consistent row index
        self.table.resizeColumnsToContents()

    def recompute_event(self):
        row = self.current_event_row
        selected_row_data = self.rows[row]

        self.recompute_btn.setStyleSheet("background-color:#4CAF50;color:white;font-weight:bold;")

        spinner = QLabel(self.recompute_btn)
        spinner.setFixedSize(24, 24)
        spinner.setAlignment(Qt.AlignCenter)
        spinner.move(
            (self.recompute_btn.width() - spinner.width()) // 2,
            (self.recompute_btn.height() - spinner.height()) // 2
        )

        movie = QMovie("spinner.gif")
        spinner.setMovie(movie)
        movie.start()
        spinner.show()

        QApplication.processEvents()


        P = float(selected_row_data[self.headers.index("p")])
        S = float(selected_row_data[self.headers.index("s")])

        recompute_event(
            run_date=self.date,
            station_name=self.station,
            event_index=row,
            P=P,
            S=S
        )
        print("Event recomputed.")


        self.load_csv(self.csv_file)


        map_file = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "plots",
            f"event_map_{row:03d}.png"
        )
        if os.path.exists(map_file):
            pixmap = QPixmap(map_file)
            self.map_label.setPixmap(
                pixmap.scaled(
                    self.map_label.width(),
                    self.map_label.height(),
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation
                )
            )


        movie.stop()
        spinner.hide()
        spinner.deleteLater()
        self.recompute_btn.setStyleSheet(
            "background-color:#FF9800;color:white;font-weight:bold;"
        )
        if hasattr(self, "current_event_row"):
            self.show_event_detail(self.current_event_row, 0)

    def handle_pick(self, time_value):

        if self.pick_mode is None:
            return

        axes = self.waveform_canvas.fig.axes

        if self.pick_mode == "p":

            self.pending_p = time_value

            for ax in axes:


                if hasattr(ax, "_phase_lines") and "p" in ax._phase_lines:
                    try:
                        ax._phase_lines["p"].remove()
                    except Exception:
                        pass

                # Draw new P line
                line = ax.axvline(
                    time_value,
                    color="blue",
                    linestyle="--"
                )

                ax._phase_lines["p"] = line

        elif self.pick_mode == "s":

            self.pending_s = time_value

            for ax in axes:


                if hasattr(ax, "_phase_lines") and "s" in ax._phase_lines:
                    try:
                        ax._phase_lines["s"].remove()
                    except Exception:
                        pass


                line = ax.axvline(
                    time_value,
                    color="red",
                    linestyle="--"
                )

                ax._phase_lines["s"] = line

        elif self.pick_mode == "f":

            self.pending_f = time_value

            for ax in axes:

                if hasattr(ax, "_phase_lines") and "f" in ax._phase_lines:
                    try:
                        ax._phase_lines["f"].remove()
                    except Exception:
                        pass

                line = ax.axvline(
                    time_value,
                    color="green",
                    linestyle="--"
                )

                ax._phase_lines["f"] = line

        self.waveform_canvas.draw_idle()

    def update_table_pick(self, phase, value):

        col = self.headers.index(phase)

        value_str = f"{value:.2f}"


        self.rows[self.current_event_row][col] = value_str


        self.table.setItem(
            self.current_event_row,
            col,
            QTableWidgetItem(value_str)
        )


        self.detail_table.setItem(
            0,
            col,
            QTableWidgetItem(value_str)
        )


        hhmm = self.format_hhmm(value)
        self.detail_table.setItem(
            1,
            col,
            QTableWidgetItem(hhmm)
        )
        self.refresh_event_detail()

    def activate_pick_p(self):
        if self.pick_mode == "p":

            if self.pending_p is not None:
                self.update_table_pick("p", self.pending_p)
                self.pending_p = None

            self.pick_mode = None
            self.pick_p_btn.setStyleSheet("")  # reset color

        else:

            self.pick_mode = "p"
            self.pick_p_btn.setStyleSheet("background-color: green; color: white;")
            self.pick_s_btn.setStyleSheet("")  # deactivate S

    def activate_pick_s(self):
        if self.pick_mode == "s":

            if self.pending_s is not None:
                self.update_table_pick("s", self.pending_s)
                self.pending_s = None

            self.pick_mode = None
            self.pick_s_btn.setStyleSheet("background-color: red; color: white;")
            self.pick_s_btn.setStyleSheet("")  # reset after confirm

        else:

            self.pick_mode = "s"
            self.pick_s_btn.setStyleSheet("background-color: red; color: white;")
            self.pick_p_btn.setStyleSheet("")  # deactivate P

    def activate_pick_f(self):

        if self.pick_mode == "f":

            if self.pending_f is not None:
                self.update_table_pick("f", self.pending_f)

                self.pending_f = None

                # NEW
                self.recompute_after_f_pick()

            self.pick_mode = None
            self.pick_f_btn.setStyleSheet("")

        else:

            self.pick_mode = "f"

            self.pick_f_btn.setStyleSheet(
                "background-color: green; color: white;"
            )

            self.pick_p_btn.setStyleSheet("")
            self.pick_s_btn.setStyleSheet("")



    def set_event_status(self, status):
        if not hasattr(self, "current_event_row"):
            return

        row = self.current_event_row


        if "Approval" not in self.headers:
            self.headers.append("Approval")
            for r in self.rows:
                r.append("")

        approval_col = self.headers.index("Approval")

        if len(self.rows[row]) <= approval_col:
            self.rows[row].append("")

        self.rows[row][approval_col] = status


        try:
            tmp = self.csv_file + ".tmp"

            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.headers)
                writer.writerows(self.rows)

            os.replace(tmp, self.csv_file)

        except PermissionError:
            QMessageBox.warning(
                self,
                "File locked",
                "CSV file is open in another program.\nClose it and try again."
            )
            return


        self.populate_day_table()

        self.detail_table.setColumnCount(len(self.headers))
        self.detail_table.setHorizontalHeaderLabels(self.headers)
        self.detail_table.setItem(0, approval_col, QTableWidgetItem(status))
        self.refresh_event_detail()

    def plot_selected_filter_only(self):
        selected_row_data = self.rows[self.current_event_row]
        data_folder = os.path.join(OUTPUT_FOLDER, f"{self.date}_{self.station}", "data")
        selected_file = self.filter_box.currentText()


        base_start = float(selected_row_data[self.headers.index("start")])
        base_end = float(selected_row_data[self.headers.index("f")])

        t_start = base_start + self.window_shift
        t_end = base_end + self.window_shift
        p_time = selected_row_data[self.headers.index("p")]
        s_time = selected_row_data[self.headers.index("s")]
        p_time = float(p_time) if p_time != "" else None
        s_time = float(s_time) if s_time != "" else None

        filter_type = None

        if selected_file == "Merged RAW":
            filter_type = "RAW"

        elif selected_file == "Merged L":
            filter_type = "L"

        elif selected_file == "Merged B":
            filter_type = "B"

        elif selected_file == "Merged H":
            filter_type = "H"


        if filter_type:

            comp_suffixes = ["N", "E", "Z"]  # Adjust if you prefer N,W,Z

            self.waveform_canvas.fig.clf()   # stronger than clear()


            for attr in ["p_lines", "s_lines"]:
                if hasattr(self.waveform_canvas, attr):
                    for line in getattr(self.waveform_canvas, attr):
                        try:
                            line.remove()
                        except Exception:
                            pass
                    setattr(self.waveform_canvas, attr, [])

            for i, comp in enumerate(comp_suffixes):

                if "RAW" in filter_type:
                    fname = f"RAW_{comp}.npy"
                    file_path = os.path.join(data_folder, fname)
                else:

                    matching_files = [
                        f for f in os.listdir(data_folder)
                        if f"_{comp}_{filter_type}.npy" in f
                    ]
                    if not matching_files:
                        print(f"[WARNING] File not found for component {comp} and filter {filter_type}")
                        continue
                    file_path = os.path.join(data_folder, matching_files[0])  # pick first match

                obj = np.load(file_path, allow_pickle=True).item()
                time = obj["time"]
                signal = np.asarray(obj["signal"])


                i0 = np.searchsorted(time, t_start)
                i1 = np.searchsorted(time, t_end)
                waveform = signal[i0:i1]


                eligible_stalta = False
                ax = self.waveform_canvas.fig.add_subplot(3, 1, i + 1)
                ax.plot(time[i0:i1], waveform, linewidth=0.5)
                ax.set_ylabel(comp)
                if i == 2:
                    ax.set_xlabel("Time (s)")


                if p_time is not None:
                    if not hasattr(self.waveform_canvas, "p_lines"):
                        self.waveform_canvas.p_lines = []
                    line = ax.axvline(p_time, linestyle="--", color="blue")
                    self.waveform_canvas.p_lines.append(line)

                if s_time is not None:
                    if not hasattr(self.waveform_canvas, "s_lines"):
                        self.waveform_canvas.s_lines = []
                    line = ax.axvline(s_time, linestyle="--", color="red")
                    self.waveform_canvas.s_lines.append(line)

                # F line
                if "f" in self.headers:
                    f_val = selected_row_data[self.headers.index("f")]
                    if f_val != "":
                        f_time = float(f_val)
                        ax.axvline(f_time, linestyle="--", color="green")

                # t0 line
                if "t0" in self.headers:
                    t0_val = selected_row_data[self.headers.index("t0")]
                    if t0_val != "":
                        t0_time = float(t0_val)
                        ax.axvline(t0_time, linestyle="--", color="purple")

                handles = []
                labels = []

                # P
                if p_time is not None:
                    line = ax.axvline(p_time, linestyle="--", color="blue")
                    handles.append(line)
                    labels.append("P")

                # S
                if s_time is not None:
                    line = ax.axvline(s_time, linestyle="--", color="red")
                    handles.append(line)
                    labels.append("S")

                # F
                if "f" in self.headers:
                    f_val = selected_row_data[self.headers.index("f")]
                    if f_val != "":
                        f_time = float(f_val)
                        line = ax.axvline(f_time, linestyle="--", color="green")
                        handles.append(line)
                        labels.append("F")

                # t0
                if "t0" in self.headers:
                    t0_val = selected_row_data[self.headers.index("t0")]
                    if t0_val != "":
                        t0_time = float(t0_val)
                        line = ax.axvline(t0_time, linestyle="--", color="purple")
                        handles.append(line)
                        labels.append("t0")

                # legend only on first subplot
                if i == 0 and handles:
                    ax.legend(handles, labels)

            self.waveform_canvas.fig.tight_layout()
            self.waveform_canvas.draw()

        else:

            file_path = os.path.join(data_folder, selected_file)
            obj = np.load(file_path, allow_pickle=True).item()
            time = obj["time"]
            signal = np.asarray(obj["signal"])
            i0 = np.searchsorted(time, t_start)
            i1 = np.searchsorted(time, t_end)
            waveform = signal[i0:i1]
            times = time[i0:i1]
            self.waveform_canvas.fig.clear()
            self.waveform_canvas.plot_event(waveform, times, p_time, s_time)
            self.waveform_canvas.draw()

    def update_event_plot(self):
        self.plot_selected_signals()

    def back_to_day_view(self):
        self.detail_widget.hide()
        self.back_button.hide()
        self.manual_btn.show()
        self.pick_start_btn.hide()
        self.pick_end_btn.hide()
        self.day_canvas.show()
        self.day_nav_toolbar.show()
        self.table.show()

        self.populate_day_table()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_A:
            self.set_event_status("A")
        elif event.key() == Qt.Key_R:
            self.set_event_status("R")

    def activate_manual_mode(self):
        if not getattr(self, "full_day_mode", True):
            # Prevent manual picking in event view
            print("Manual picking only allowed in full-day view")
            return

        self.manual_mode = True
        self.manual_start = None
        self.manual_end = None
        self.manual_pick_mode = None
        print("Manual event picking activated")


        self.pick_start_btn.show()
        self.pick_end_btn.show()
    def pick_start(self):
        if self.manual_mode:
            self.manual_pick_mode = "start"

            x_init = self.manual_start if self.manual_start else 0
            self.start_line = DraggableVLine(self.day_ax, x_init, color="blue", callback=self.update_manual_start)

    def pick_end(self):
        if self.manual_mode:
            self.manual_pick_mode = "end"

            x_init = self.manual_end if self.manual_end else 0
            self.end_line = DraggableVLine(self.day_ax, x_init, color="red", callback=self.update_manual_end)

    def update_manual_start(self, x):
        self.manual_start = x
        print(f"Manual start updated: {x:.2f}")

    def update_manual_end(self, x):
        self.manual_end = x
        print(f"Manual end updated: {x:.2f}")

    def update_day_cursor(self, event):
        if event.xdata is None:  # cursor outside the axes
            return

        # get current y-axis limits
        ymin, ymax = self.ax.get_ylim()

        # set the line x and y data
        self.day_cursor_line.set_xdata([event.xdata, event.xdata])
        self.day_cursor_line.set_ydata([ymin, ymax])

        # redraw
        self.ax.figure.canvas.draw_idle()

    def shift_window(self, seconds):
        if not hasattr(self, "current_event_row"):
            return

        self.window_shift += seconds



        self.update_event_plot()

    def __init__(self, date, station):
        super().__init__()

        self.date = date
        self.station = station

        from datetime import datetime

        day_name = datetime.strptime(
            date,
            "%Y-%m-%d"
        ).strftime("%A")

        self.setWindowTitle(
            f"LESSLA - Events for {station} {date} ({day_name})"
        )
        self.showMaximized()

        self.pick_mode = None
        self.p_lines = []
        self.s_lines = []

        self.manual_mode = False
        self.manual_start = None
        self.manual_end = None
        self.manual_pick_mode = None

        self.pending_p = None
        self.pending_s = None
        self.pending_f = None

        central = QWidget()
        self.setCentralWidget(central)

        self.main_layout = QVBoxLayout(central)
        self.main_layout.setContentsMargins(10, 10, 10, 10)

        manual_row = QHBoxLayout()

        self.manual_btn = QPushButton("Find Manually")
        self.manual_btn.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold;"
        )
        self.manual_btn.clicked.connect(self.activate_manual_mode)

        self.pick_start_btn = QPushButton("Pick Start")
        self.pick_start_btn.clicked.connect(self.pick_start)
        self.pick_start_btn.hide()  # initially hidden

        self.pick_end_btn = QPushButton("Pick End")
        self.pick_end_btn.clicked.connect(self.pick_end)
        self.pick_end_btn.hide()  # initially hidden

        self.add_manual_event_btn = QPushButton("ADD")
        self.add_manual_event_btn.setStyleSheet(
            "background-color:#2196F3;color:white;font-weight:bold;"
        )
        self.add_manual_event_btn.clicked.connect(self.create_manual_event)
        self.add_manual_event_btn.hide()  # initially hidden



        manual_row.addWidget(self.manual_btn)
        manual_row.addWidget(self.pick_start_btn)
        manual_row.addWidget(self.pick_end_btn)
        manual_row.addWidget(self.add_manual_event_btn)
        manual_row.addStretch()

        self.main_layout.insertLayout(0, manual_row)


        self.day_canvas = FigureCanvas(Figure(figsize=(8, 3)))
        self.day_ax = self.day_canvas.figure.add_subplot(111)
        self.main_layout.addWidget(self.day_canvas)

        self.day_nav_toolbar = NavigationToolbar(self.day_canvas, self)
        self.main_layout.addWidget(self.day_nav_toolbar)

        self.back_button = QPushButton("← Back to Day Overview")
        self.back_button.clicked.connect(self.back_to_day_view)
        self.back_button.hide()
        self.main_layout.addWidget(self.back_button)




        self.table = QTableWidget()
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.show_event_detail)

        self.main_layout.addWidget(self.table)


        self.detail_widget = QWidget()
        self.detail_layout = QVBoxLayout(self.detail_widget)


        self.detail_table = QTableWidget()
        self.detail_table.setFixedHeight(120)
        self.detail_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.detail_table.setEditTriggers(
            QTableWidget.DoubleClicked | QTableWidget.EditKeyPressed
        )

        self.detail_table.cellChanged.connect(
            self.azimuth_cell_changed
        )

        self.detail_layout.addWidget(self.detail_table)


        comment_row = QHBoxLayout()

        self.comment_label = QLabel("Comment:")
        self.comment_label.setStyleSheet("font-weight:bold;")

        self.comment_input = QLineEdit()
        self.comment_input.setPlaceholderText("Write comment and press Enter...")
        self.comment_input.returnPressed.connect(self.save_comment)

        comment_row.addWidget(self.comment_label)
        comment_row.addWidget(self.comment_input)

        self.detail_layout.addLayout(comment_row)


        self.bottom_layout = QHBoxLayout()
        self.detail_layout.addLayout(self.bottom_layout)


        self.left_panel = QWidget()
        left_layout = QVBoxLayout(self.left_panel)


#
        self.window_shift = 0
        button_row = QHBoxLayout()

        self.type_btn = QPushButton("Type")
        self.type_menu = QMenu(self)

        for t in ["Near", "Local", "Regional", "Teleseismic", "Blast"]:
            action = QAction(t, self)
            action.triggered.connect(lambda checked, x=t: self.set_event_type(x))
            self.type_menu.addAction(action)

        self.type_btn.setMenu(self.type_menu)

        self.type_btn.setStyleSheet(
            "background-color:#9C27B0;color:white;font-weight:bold;"
        )

        button_row.addWidget(self.type_btn)

        self.quality_btn = QPushButton("Quality")
        self.quality_menu = QMenu(self)

        for q in ["A: Clear P and S picks, Azimuth H and B agree < 90", "B: Clear P and S picks, Azimuth H and B do not agree >90", "C: Unclear P or S picks"]:
            action = QAction(q, self)
            action.triggered.connect(
                lambda checked, x=q: self.set_quality(x)
            )
            self.quality_menu.addAction(action)

        self.quality_btn.setMenu(self.quality_menu)

        button_row.addWidget(self.quality_btn)

        self.approve_btn = QPushButton("Approve ✔")
        self.approve_btn.setStyleSheet(
            "background-color:#4CAF50;color:white;font-weight:bold;"
        )
        self.approve_btn.clicked.connect(lambda: self.set_event_status("A"))

        self.reject_btn = QPushButton("Reject ✖")
        self.reject_btn.setStyleSheet(
            "background-color:#F44336;color:white;font-weight:bold;"
        )
        self.reject_btn.clicked.connect(lambda: self.set_event_status("R"))

        self.pick_p_btn = QPushButton("P")
        self.pick_p_btn.clicked.connect(self.activate_pick_p)

        self.pick_s_btn = QPushButton("S")
        self.pick_s_btn.clicked.connect(self.activate_pick_s)

        self.pick_f_btn = QPushButton("F")
        self.pick_f_btn.clicked.connect(self.activate_pick_f)

        self.recompute_btn = QPushButton("Recompute")
        self.recompute_btn.setStyleSheet(
            "background-color:#FF9800;color:white;font-weight:bold;"
        )
        self.recompute_btn.clicked.connect(self.recompute_event)

        small_buttons = {
            self.pick_p_btn,
            self.pick_s_btn,
            self.pick_f_btn
        }

        for b in [
            self.approve_btn,
            self.reject_btn,
            self.pick_p_btn,
            self.pick_s_btn,
            self.pick_f_btn,
            self.recompute_btn,
        ]:
            b.setMinimumHeight(28)

            if b in small_buttons:
                b.setFixedSize(28, 28)

            button_row.addWidget(b)

        left_layout.addLayout(button_row)



        self.pie_layout_container = QHBoxLayout()
        left_layout.addLayout(self.pie_layout_container)


        self.map_label = QLabel()
        self.map_label.setAlignment(Qt.AlignCenter)
        self.map_label.setStyleSheet("border:1px solid black;")

        left_layout.addWidget(self.map_label, stretch=1)

        self.bottom_layout.addWidget(self.left_panel, stretch=1)

        self.waveform_panel = QWidget()
        self.waveform_layout = QVBoxLayout(self.waveform_panel)

        shift_row = QHBoxLayout()

        self.shift_back_60 = QPushButton("⟸ 60s")
        self.shift_back_10 = QPushButton("⟸ 10s")
        self.shift_fwd_10 = QPushButton("10s ⟹")
        self.shift_fwd_60 = QPushButton("60s ⟹")

        self.shift_back_60.clicked.connect(lambda: self.shift_window(-60))
        self.shift_back_10.clicked.connect(lambda: self.shift_window(-10))
        self.shift_fwd_10.clicked.connect(lambda: self.shift_window(+10))
        self.shift_fwd_60.clicked.connect(lambda: self.shift_window(+60))

        for b in [
            self.shift_back_60,
            self.shift_back_10,
            self.shift_fwd_10,
            self.shift_fwd_60
        ]:
            b.setFixedHeight(26)
            b.setStyleSheet("background-color:#607D8B;color:white;")

        shift_row.addWidget(self.shift_back_60)
        shift_row.addWidget(self.shift_back_10)
        shift_row.addWidget(self.shift_fwd_10)
        shift_row.addWidget(self.shift_fwd_60)
        shift_row.addStretch()

        top_controls = QHBoxLayout()
        top_controls.setSpacing(10)

        self.signal_groups = {
            "RAW": ["N", "E", "Z"],
            "High-pass (H)": ["N", "E", "Z"],
            "Band-pass (B)": ["N", "E", "Z"],
            "Low-pass (L)": ["N", "E", "Z"],
            "Azimuth": ["H", "B", "L"],
            "Coherence": ["H", "B", "L"],
            "Incidence": ["H", "B", "L"],
        }

        self.checkboxes = {}

        self.checkbox_row = QHBoxLayout()
        self.checkbox_row.setSpacing(10)

        top_controls.addLayout(self.checkbox_row)

        top_controls.addStretch()

        top_controls.addLayout(shift_row)

        self.waveform_layout.addLayout(top_controls)

        for group_name, components in self.signal_groups.items():
            from PySide6.QtWidgets import QGroupBox, QSizePolicy
            group_box = QGroupBox(group_name)

            group_box.setStyleSheet("""
                QGroupBox {
                    font-weight: bold;
                    border: 1px solid #444;
                    border-radius: 6px;
                    padding-top: 18px;  
                    margin-top: 6px;
                }

                QGroupBox::title {
                    subcontrol-origin: margin;
                    subcontrol-position: top center;
                    padding: 0 5px;
                }
            """)
            group_box.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
            group_box.setMaximumWidth(120)

            vbox = QVBoxLayout()
            vbox.setContentsMargins(4, 4, 4, 4)
            vbox.setSpacing(2)

            group_box.setLayout(vbox)

            row = QHBoxLayout()
            row.setSpacing(2)
            row.setContentsMargins(0, 0, 0, 0)
            vbox.addLayout(row)



            self.checkboxes[group_name] = {}

            for comp in components:
                cb = QCheckBox(comp)

                cb.setFixedHeight(18)  # compress vertically
                cb.setStyleSheet("""
                    QCheckBox {
                        font-size: 10px;
                        spacing: 2px;
                        margin: 0px;
                        padding: 0px;
                    }
                """)
                cb.stateChanged.connect(self.update_event_plot)

                row.addWidget(cb)
                self.checkboxes[group_name][comp] = cb

            self.checkbox_row.addWidget(group_box)

        self.checkbox_row.addStretch()


        legend_widget = QWidget()
        legend_widget.setStyleSheet("""
            QWidget {
                background-color: white;
                border: 1px solid #cccccc;
                border-radius: 8px;
            }
        """)

        legend_layout = QHBoxLayout(legend_widget)
        legend_layout.setContentsMargins(8, 4, 8, 4)
        legend_layout.setSpacing(10)

        def make_key(label, color):
            w = QLabel(f"● {label}")
            w.setStyleSheet(f"""
                QLabel {{
                    color: {color};
                    font-weight: bold;
                    font-size: 11px;
                }}
            """)
            return w

        legend_layout.addWidget(make_key("t0", "purple"))
        legend_layout.addWidget(make_key("P", "blue"))
        legend_layout.addWidget(make_key("S", "red"))
        legend_layout.addWidget(make_key("F", "green"))


        self.waveform_canvas = WaveformCanvas(self)
        waveform_row = QHBoxLayout()


        waveform_row.addWidget(self.waveform_canvas, stretch=1)

        # STA/LTA buttons panel
        self.stalta_panel = QWidget()
        self.stalta_layout = QVBoxLayout(self.stalta_panel)
        self.stalta_layout.setAlignment(Qt.AlignTop)

        waveform_row.addWidget(self.stalta_panel)

        self.waveform_layout.addLayout(waveform_row)


        self.waveform_nav_toolbar = NavigationToolbar(self.waveform_canvas, self)
        self.waveform_layout.addWidget(self.waveform_nav_toolbar)

        self.bottom_layout.addWidget(self.waveform_panel, stretch=2)

       # ADD DETAIL VIEW
        self.detail_widget.hide()
        self.main_layout.addWidget(self.detail_widget)


        self.csv_file = os.path.join(
            OUTPUT_FOLDER,
            f"{date}_{station}",
            "reports",
            f"true_event_catalog_{station}_{date}.csv"
        )

        self.load_csv(self.csv_file)
        self.display_columns = [
            "start", "p", "s", "f",
            "duration", "distance", "region",
            "t0", "md", "ml", "Approval"
        ]

    def plot_full_day_waveform(self):
        data_folder = os.path.join(OUTPUT_FOLDER, f"{self.date}_{self.station}", "data")
        if not os.path.exists(data_folder):
            print("[WARNING] No data folder for full-day plot")
            return

        files = sorted([f for f in os.listdir(data_folder) if "_Z_H" in f and f.endswith(".npy")])
        if not files:
            print("[WARNING] HHZ file not found")
            return

        obj = np.load(os.path.join(data_folder, files[0]), allow_pickle=True).item()
        time = obj["time"]
        signal = obj["signal"].astype(float)


        signal -= np.mean(signal)
        std = np.std(signal)
        if std > 0:
            signal /= std

        self.day_ax.clear()
        self.day_ax.plot(time / 3600, signal, linewidth=0.5, color="royalblue")
        self.day_ax.set_title("Full Day HHZ", fontsize=8)
        self.day_ax.set_xlabel("Time (UTC) [hours]", fontsize=8)
        self.day_ax.set_ylabel("Amplitude", fontsize=8)

        # Set x-axis to show every hour
        hours = np.arange(0, 25, 1)  # 0, 1, 2, ..., 24
        self.day_ax.set_xticks(hours)
        self.day_ax.set_xticklabels([f"{int(h)}:00" for h in hours], rotation=45)
        self.day_ax.grid(True, linestyle="--", alpha=0.5)

        # Get y-limits for text placement
        ymin, ymax = self.day_ax.get_ylim()
        text_y = ymax * 0.95


        if hasattr(self, "rows") and "start" in self.headers and "f" in self.headers:
            start_idx = self.headers.index("start")
            end_idx = self.headers.index("f")
            for i, row in enumerate(self.rows, start=1):  # index starting at 1
                try:
                    t_start = float(row[start_idx]) / 3600  # convert seconds to hours
                    t_end = float(row[end_idx]) / 3600
                    # shaded box
                    self.day_ax.axvspan(t_start, t_end, color="green", alpha=0.2)
                    # index number
                    x_center = (t_start + t_end) / 2
                    self.day_ax.text(x_center, text_y, str(i), color="black",
                                     ha="center", va="top", fontsize=8, fontweight="bold")
                except Exception:
                    continue


        if hasattr(self, "rows") and "Start" in self.headers:
            idx = self.headers.index("Start")
            for row in self.rows:
                try:
                    t = float(row[idx]) / 3600
                    self.day_ax.axvline(t, linewidth=0.6, alpha=0.3, color="red")
                except:
                    pass

        self.day_canvas.mpl_connect("button_press_event", self.day_click)
        self.day_canvas.figure.tight_layout()
        self.day_canvas.draw()

    def day_click(self, event):
        if not self.manual_mode or event.xdata is None:
            return

        t = float(event.xdata)   # convert hours to seconds

        if self.manual_start is None:
            # first click = start
            self.manual_start = t*3600
            if hasattr(self, "start_line"):
                self.start_line.line.set_xdata([event.xdata, event.xdata])
                self.day_canvas.draw()
            else:
                self.start_line = DraggableVLine(self.day_ax, event.xdata, color="blue",
                                                 callback=self.update_manual_start)

            print(f"Manual start placed at {self.manual_start:.2f} s")

        elif self.manual_end is None:
            # second click = end
            self.manual_end = t*3600
            if hasattr(self, "end_line"):
                self.end_line.line.set_xdata([event.xdata, event.xdata])
                self.day_canvas.draw()
            else:
                self.end_line = DraggableVLine(self.day_ax, event.xdata, color="red", callback=self.update_manual_end)

            print(f"Manual end placed at {self.manual_end:.2f} s")

            # Show ADD button now that both start and end are defined
            self.add_manual_event_btn.show()

    def create_manual_event(self):
        if self.manual_start is None or self.manual_end is None:
            QMessageBox.warning(self, "Incomplete", "Pick both start and end first!")
            return

        start = min(self.manual_start, self.manual_end)
        end = max(self.manual_start, self.manual_end)

        new_row = [""] * len(self.headers)
        new_row[self.headers.index("start")] = f"{start:.2f}"
        new_row[self.headers.index("f")] = f"{end:.2f}"
        new_row[self.headers.index("p")] = f"{start:.2f}"
        new_row[self.headers.index("s")] = f"{start:.2f}"

        self.rows.append(new_row)

        with open(self.csv_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(self.headers)
            writer.writerows(self.rows)

        print("Manual event added")

        # Reset manual picking
        self.manual_start = None
        self.manual_end = None
        self.add_manual_event_btn.hide()
        if hasattr(self, "start_line"):
            self.start_line.line.remove()
            del self.start_line
        if hasattr(self, "end_line"):
            self.end_line.line.remove()
            del self.end_line
        self.day_canvas.draw()

        # Reload table and plot
        self.load_csv(self.csv_file)

    def load_csv(self, csv_file):
        if not os.path.exists(csv_file):
            print(f"[ERROR] CSV not found: {csv_file}")
            return

        with open(csv_file, "r", newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            data = list(reader)

        if not data:
            print("[WARNING] CSV empty")
            return

        self.headers = data[0]
        self.rows = data[1:]

        if "Type" not in self.headers:
            self.headers.append("Type")
            for r in self.rows:
                r.append("")


        if "Quality" not in self.headers:
            self.headers.append("Quality")
            for r in self.rows:
                r.append("")


        if "azimuth_auto" not in self.headers:
            self.headers.append("azimuth_auto")
            az_col = self.headers.index("azimuth")

            for r in self.rows:
                r.append(r[az_col])


        if "azimuth_pick" not in self.headers:
            self.headers.append("azimuth_pick")

            az_col = self.headers.index("azimuth")

            for r in self.rows:
                # Existing azimuth is assumed to be automatic
                r.append("A")

        self.populate_day_table()
        self.plot_full_day_waveform()

    def azimuth_cell_changed(self, row, column):
        if not hasattr(self, "current_event_row"):
            return

        # Only respond to the first row
        if row != 0:
            return

        # Only respond to the azimuth column
        if "azimuth" not in self.headers:
            return

        az_col = self.headers.index("azimuth")

        if column != az_col:
            return

        item = self.detail_table.item(row, column)

        if item is None:
            return

        text = item.text().strip()

        # Original value
        old_value = self.rows[self.current_event_row][az_col]

        try:
            azimuth = float(text)

            # Azimuth convention: 0 <= azimuth < 360
            if not 0 <= azimuth < 360:
                raise ValueError

        except ValueError:

            QMessageBox.warning(
                self,
                "Invalid Azimuth",
                "Please enter an azimuth between 0 and 360°."
            )

            # Restore previous value
            with QSignalBlocker(self.detail_table):
                item.setText(old_value)

            return

        # Format value consistently
        value_str = f"{azimuth:.2f}"


        self.rows[self.current_event_row][az_col] = value_str




        try:

            tmp = self.csv_file + ".tmp"

            with open(tmp, "w", newline="", encoding="utf-8") as f:

                writer = csv.writer(f)

                writer.writerow(self.headers)
                writer.writerows(self.rows)

            os.replace(tmp, self.csv_file)

        except PermissionError:

            QMessageBox.warning(
                self,
                "File locked",
                "CSV file is open in another program.\n"
                "Close it and try again."
            )

            return


        with QSignalBlocker(self.detail_table):
            item.setText(value_str)

        print(
            f"[AZIMUTH] Manual azimuth set to "
            f"{value_str}° for event {self.current_event_row + 1}"
        )

    def azimuth_pick_changed(self, row, text):

        if row < 0 or row >= len(self.rows):
            return

        try:
            az_pick_col = self.headers.index("azimuth_pick")
        except ValueError:
            return

        if text == "Manual":
            value = "M"
        else:
            value = "A"

        # Update internal data
        self.rows[row][az_pick_col] = value

        print(
            f"[AZIMUTH] Event {row + 1}: "
            f"{'Manual' if value == 'M' else 'Automatic'}"
        )

        # Save CSV
        self.write_current_csv()

    def show_event_detail(self, row, column):
        self.current_event_row = row
        self.window_shift = 0
        selected_row_data = self.rows[row]

        # --- Load existing comment ---
        if "Comment" in self.headers:
            col = self.headers.index("Comment")

            if col < len(selected_row_data):
                self.comment_input.setText(selected_row_data[col])
            else:
                self.comment_input.clear()
        else:
            self.comment_input.clear()

        # --- Hide full table, show detail layout ---
        self.back_button.show()
        self.pick_start_btn.hide()
        self.pick_end_btn.hide()
        self.manual_btn.hide()
        self.day_canvas.hide()
        self.day_nav_toolbar.hide()
        self.table.hide()

        self.detail_widget.show()

        # --- Show pinned row ---
        self.detail_table.clearContents()
        self.detail_table.setColumnCount(len(self.headers))
        self.detail_table.setHorizontalHeaderLabels(self.headers)
        self.detail_table.setRowCount(2)

        from PySide6.QtCore import Qt, QSignalBlocker

        for col_idx, value in enumerate(selected_row_data):

            header = self.headers[col_idx]


            if header == "azimuth_pick":

                combo = QComboBox()
                combo.addItems(["Automatic", "Manual"])

                if value == "M":
                    combo.setCurrentText("Manual")
                else:
                    combo.setCurrentText("Automatic")

                combo.currentTextChanged.connect(
                    lambda text, r=row: self.azimuth_pick_changed(r, text)
                )

                self.detail_table.setCellWidget(0, col_idx, combo)

            else:
                item = QTableWidgetItem(value)

                # Only azimuth itself should be editable
                if header == "azimuth":
                    item.setFlags(item.flags() | Qt.ItemIsEditable)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)

                self.detail_table.setItem(0, col_idx, item)

            # --- new row (HH:MM) ---
            if header in ["start", "f", "p", "s"]:
                formatted = self.format_hhmm(value)
            else:
                formatted = ""

            item2 = QTableWidgetItem(formatted)

            # Second row is never editable
            item2.setFlags(item2.flags() & ~Qt.ItemIsEditable)

            self.detail_table.setItem(1, col_idx, item2)

        self.detail_table.setVerticalHeaderLabels(
            ["Seconds", "HH:MM:SS"]
        )



        from matplotlib.figure import Figure
        from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
        from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel, QHBoxLayout
        from PySide6.QtCore import Qt

        try:
            channels_str = [
                c.strip()
                for c in selected_row_data[self.headers.index("channels")].split(",")
            ]
        except ValueError:
            channels_str = []

        filters = ["H", "B", "L"]


        try:
            channels_str = [
                c.strip()
                for c in selected_row_data[self.headers.index("channels")].split(",")
                if c.strip()  # avoid empty strings
            ]
        except ValueError:
            channels_str = []


        if not channels_str:
            if hasattr(self, "pie_frame"):
                self.pie_frame.hide()
        else:
            # make sure frame exists and is visible
            if not hasattr(self, "pie_frame"):
                # --- create frame as before ---
                self.pie_frame = QFrame()
                self.pie_frame.setMaximumHeight(180)
                self.pie_frame.setStyleSheet("""
                    QFrame {
                        background-color: #1e1e1e;
                        border: 2px solid #444;
                        border-radius: 10px;
                    }
                """)
                frame_layout = QVBoxLayout(self.pie_frame)

                title = QLabel("Triggers across filters:")
                title.setAlignment(Qt.AlignCenter)
                title.setStyleSheet("""
                    QLabel {
                        color: white;
                        font-size: 14px;
                        font-weight: bold;
                        padding: 4px;
                    }
                """)
                frame_layout.addWidget(title)

                self.inner_pie_layout = QHBoxLayout()
                frame_layout.addLayout(self.inner_pie_layout)

                self.pie_layout_container.addWidget(self.pie_frame)
            else:
                self.pie_frame.show()
                # clear previous pies
                for i in reversed(range(self.inner_pie_layout.count())):
                    item = self.inner_pie_layout.itemAt(i)
                    widget = item.widget()
                    if widget:
                        widget.setParent(None)


            filters = ["H", "B", "L"]
            for filt in filters:
                fig = Figure(figsize=(2.2, 2.2), dpi=140)
                fig.patch.set_facecolor("#1e1e1e")
                canvas = FigureCanvas(fig)
                ax = fig.add_subplot(111)
                ax.set_facecolor("#1e1e1e")

                triggered = sum(
                    1 for c in channels_str if "_" in c and c.split("_")[1] == filt
                )
                total = 3
                sizes = [triggered, total - triggered]
                colors = ["#4CAF50", "#444444"]

                wedges, texts = ax.pie(
                    sizes,
                    startangle=90,
                    colors=colors,
                    wedgeprops={"linewidth": 2, "edgecolor": "#1e1e1e", "antialiased": True}
                )

                ax.text(
                    0, 0,
                    filt,
                    ha="center",
                    va="center",
                    fontsize=8,
                    fontweight="bold",
                    color="white"
                )

                ax.set_aspect("equal")
                ax.axis("off")
                canvas.draw()
                self.inner_pie_layout.addWidget(canvas)


        plots_folder = os.path.join(OUTPUT_FOLDER, f"{self.date}_{self.station}", "plots")
        waveform_file = os.path.join(plots_folder, f"Event_{row}_waveforms.png")
        map_file = os.path.join(plots_folder, f"event_map_{row:03d}.png")

        if os.path.exists(map_file):
            pixmap_map = QPixmap(map_file)
            self.map_label.setPixmap(pixmap_map.scaled(
                self.map_label.width(), self.map_label.height(),
                Qt.KeepAspectRatio, Qt.SmoothTransformation
            ))
        else:
            self.map_label.setText(f"Map not found: event_map_{row:03d}.png")

        data_folder = os.path.join(
            OUTPUT_FOLDER,
            f"{self.date}_{self.station}",
            "data"
        )

        if not os.path.exists(data_folder):
            print("[ERROR] Data folder not found")
            return


        selected = self.get_selected_signals()

        if selected:
            self.plot_selected_signals()
            return

        if not selected:
            # default to something sensible
            self.checkboxes["High-pass (H)"]["Z"].setChecked(True)
            selected = ["Z_H"]

        self.plot_selected_signals()

        self.setFocus()
        self.detail_table.resizeColumnsToContents()

# === Entry point ===
if __name__ == "__main__":
    app=QApplication.instance()
    if not app:
        app=QApplication(sys.argv)
    app.setWindowIcon(QIcon(LOGO_PATH))  # global app icon
    splash = SplashScreen()
    splash.show()

    sys.exit(app.exec())

