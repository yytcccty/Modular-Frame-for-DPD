import os
import re
from multiprocessing import Process, Queue, freeze_support
from PIL import Image
import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QThread, pyqtSignal, QObject, QLocale, QSettings, QTimer, Qt
from PyQt6.QtWidgets import QMainWindow, QApplication, QVBoxLayout, QHBoxLayout, QWidget, QPushButton, QTextEdit, \
    QStatusBar, QDoubleSpinBox, QSpinBox, QLabel, QTabWidget, QFileDialog, QMessageBox, QDialog, QSizePolicy, \
    QProgressBar, QGraphicsView, QFrame

from ENV import DPD_Env_process, MAP_PADDING

# Auto step button control
AUTO_STEP_STATUS = [{"text": "Auto Step", "tip": "Enable Auto Step"}, {"text": "Stop", "tip": "Disable Auto Step"}]

# Figure plot parameters
PLOT_DEPOT_SIZE = 15  # Depot symbol size
PLOT_DEPOT_PEN_COLOR = "#008362"  # Depot symbol edge color
PLOT_DEPOT_BRUSH_COLOR = "#7B4CB1"  # Depot symbol face color

PLOT_UAV_SIZE = 10  # UAV symbol size
PLOT_UAV_PEN_COLOR = "#000000"  # UAV symbol edge color
PLOT_UAV_BRUSH_COLOR = "#91D9FF"  # UAV symbol face color

PLOT_REQUEST_SIZE = 7  # Request symbol size
PLOT_REQUEST_P_BRUSH_COLOR = "#FFBC7E"  # Request pickup node symbol face color
PLOT_REQUEST_D_BRUSH_COLOR = "#F27635"  # Request delivery node symbol face color
PLOT_REQUEST_SYMBOL_COLOR = "#000000"  # Request symbol edge color
PLOT_REQUEST_UNHOOKED_LINE_COLOR = ["#C0A99A", "#FFF649"]  # Unhooked request line (from pickup to delivery nodes) color
PLOT_REQUEST_HOOKED_LINE_COLOR = ["b", "#B0FFFF"]  # Hooked request line (from UAV to corresponding delivery node) color
PLOT_REQUEST_FOCUSED_LINE_COLOR = PLOT_REQUEST_HOOKED_LINE_COLOR  # Line color in focused mode

PLOT_BAR_COLOR_MAP = pg.ColorMap(
    pos=[0., 0.3, 1],
    color=[
        "#670000",  # Dead Read
        "#FCDA73",  # Unwell Yellow
        "#55BB8A",  # Healthy Green
    ]
)

# Application setting parameters
ORGANIZATION_NAME = "HPU"  # Organization parameter name
APPLICATION_NAME = "ModularDPD"  # Application parameter name
DATASET_PATH_NAME = "datasetPath"  # Dataset file path parameter name
GEOMETRY_NAME = "geometry"  # Application geometry parameter name
WINDOW_STATE_NAME = "windowState"  # Application window state parameter name


class Listener(QObject):  # The class that monitors the data returned from the process
    received = pyqtSignal(tuple)

    def __init__(self, data_queue: Queue):
        super().__init__()
        self.data_queue = data_queue
        self._is_running = True

    def run(self):
        while self._is_running:
            try:
                item = self.data_queue.get(timeout=0.1)
                self.received.emit(item)
            except:
                pass

    def stop(self):
        self._is_running = False


class BlockDialog(QDialog):  # Dialog class that blocks the whole application
    def __init__(self, parent, info, cmd_queue, data_queue):
        super().__init__(parent)
        self.setWindowTitle("Waiting")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setFixedSize(300, 120)
        self.cmd_queue = cmd_queue
        self.data_queue = data_queue

        self.progressbar = QProgressBar()
        self.progressbar.setRange(0, 0)
        self.progressbar.setFormat("%v / %m")

        info_label = QLabel(info)

        dialog_layout = QVBoxLayout(self)
        dialog_layout.addWidget(info_label, alignment=Qt.AlignmentFlag.AlignCenter)
        dialog_layout.addWidget(self.progressbar)

    def update_progress(self, finished, total):
        self.progressbar.setRange(0, total)
        self.progressbar.setValue(finished)

    def closeEvent(self, e):
        self.cmd_queue.put(("cancel", None))
        super().closeEvent(e)


class PlotGraphContainer(QWidget):
    class PercentAxis(pg.AxisItem):
        def tickStrings(self, values: list[float], scale: float, spacing: float):
            return [f"{v * scale * 100:.0f}%" for v in values]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.legend_height = 60
        self.bar_width = 140
        self.container_m = QWidget(self)
        self.plot_m = pg.PlotWidget(self.container_m, background="w")
        self.plot_m.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

        self.container_b = QWidget(self)
        self.plot_b = pg.PlotWidget(background="w")
        self.plot_b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.plot_b.setFixedWidth(self.bar_width)
        self.plot_b.setAxisItems({
            "bottom": self.PercentAxis("bottom"),
            "top": self.PercentAxis("top"),
        })

        container_b_layout = QVBoxLayout(self.container_b)
        container_b_layout.setContentsMargins(0, 0, 0, 0)
        container_b_layout.setSpacing(0)
        container_b_layout.addWidget(self.plot_b)

        colorbar_b = pg.ColorBarItem(
            values=(0, 1),
            colorMap=PLOT_BAR_COLOR_MAP,
            orientation='h',
            interactive=False,
            label=None
        )
        bottom_axis = colorbar_b.getAxis('bottom')
        bottom_axis.setTicks([[(0.07, "0%"), (0.5, "50%"), (0.88, "100%")]])
        bottom_axis.setStyle(tickLength=0)

        container_b_colorbar = pg.GraphicsLayoutWidget()
        container_b_colorbar.setBackground(None)
        container_b_colorbar.addItem(colorbar_b)
        container_b_colorbar.setFixedHeight(self.legend_height)
        container_b_colorbar.setFixedWidth(self.bar_width)
        container_b_colorbar.ci.layout.setContentsMargins(0, 10, 0, 0)

        self.bar_b = pg.BarGraphItem(x0=[], width=[], y=[], height=[], pen=None)

        self.canvas_b = self.plot_b.getPlotItem()
        self.canvas_b.addItem(self.bar_b)
        self.canvas_b.setContentsMargins(0, 0, 0, 0)
        self.canvas_b.hideButtons()
        self.canvas_b.showAxes(selection=(False, True, False, True), showValues=False)

        self.view_box_b = self.canvas_b.getViewBox()

        self.pic_bg = pg.ImageItem()
        self.pic_bg.setZValue(-10)
        self.scatter_D = pg.ScatterPlotItem(
            size=PLOT_DEPOT_SIZE,
            pen=pg.mkPen(PLOT_DEPOT_PEN_COLOR),
            brush=pg.mkBrush(PLOT_DEPOT_BRUSH_COLOR),
        )
        self.scatter_D.setZValue(10)
        self.scatter_U = pg.ScatterPlotItem(
            size=PLOT_UAV_SIZE,
            pen=pg.mkPen(PLOT_UAV_PEN_COLOR),
            brush=pg.mkBrush(PLOT_UAV_BRUSH_COLOR),
        )
        self.scatter_U_Brush = None
        self.scatter_U.setZValue(20)
        self.line_unhooked = pg.PlotDataItem(
            connect='pairs',
            symbol='s',
            symbolPen=PLOT_REQUEST_SYMBOL_COLOR,
            symbolSize=PLOT_REQUEST_SIZE,
        )
        self.line_hooked = pg.PlotDataItem(
            connect='pairs',
            symbolPen=PLOT_UAV_PEN_COLOR,
        )
        self.line_focused = pg.PlotDataItem(
            connect='pairs',
            symbolPen=PLOT_UAV_PEN_COLOR,
        )
        self.line_focused.curve.setZValue(1)
        self.line_focused.scatter.setZValue(0)

        self.canvas_m = self.plot_m.getPlotItem()
        self.canvas_m.addItem(self.pic_bg)
        self.canvas_m.showAxes(selection=(True, True, True, True), showValues=(True, True, True, True))
        self.canvas_m.setContentsMargins(0, 0, 0, 0)
        self.canvas_m.hideButtons()

        self.legend_m = self.canvas_m.addLegend(offset=None, colCount=4)
        self.legend_m.setParentItem(None)
        self.legend_m.setLabelTextColor('k')

        self.canvas_m.addItem(self.scatter_D)
        self.legend_m.addItem(self.scatter_D, "Depot")
        self.canvas_m.addItem(self.scatter_U)
        self.legend_m.addItem(self.scatter_U, "UAV")
        self.canvas_m.addItem(self.line_unhooked)
        pickup_legend_sample = pg.ScatterPlotItem(
            symbol='s',
            size=PLOT_REQUEST_SIZE,
            pen=PLOT_REQUEST_SYMBOL_COLOR,
            brush=PLOT_REQUEST_P_BRUSH_COLOR,
        )
        self.legend_m.addItem(pickup_legend_sample, "Pickup Point")
        delivery_legend_sample = pg.ScatterPlotItem(
            symbol='s',
            size=PLOT_REQUEST_SIZE,
            pen=PLOT_REQUEST_SYMBOL_COLOR,
            brush=PLOT_REQUEST_D_BRUSH_COLOR,
        )

        self.legend_m.addItem(delivery_legend_sample, "Delivery Point")
        self.canvas_m.addItem(self.line_hooked)
        self.canvas_m.addItem(self.line_focused)

        self.view_box_m = self.canvas_m.getViewBox()
        self.view_box_m.setAspectLocked(True, ratio=1.0)

        self.legend_displayer_m = QGraphicsView()
        self.legend_displayer_m.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.legend_displayer_m.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.legend_displayer_m.setBackgroundBrush(Qt.GlobalColor.transparent)
        self.legend_displayer_m.setFrameShape(QFrame.Shape.NoFrame)
        self.legend_displayer_m.setScene(pg.GraphicsScene())
        self.legend_displayer_m.scene().addItem(self.legend_m)
        self.legend_displayer_m.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.legend_displayer_m.setFixedHeight(self.legend_height)

        self._ratio = 1.0
        self.expected_range = None
        self.U_list = None
        self.U_id = 0
        self.plot_mode = "Global"

        layout_m = QVBoxLayout()
        layout_m.setSpacing(0)
        layout_m.setContentsMargins(0, 0, 0, 0)
        layout_m.addWidget(self.container_m, stretch=1)
        layout_m.addWidget(self.legend_displayer_m, stretch=0, alignment=Qt.AlignmentFlag.AlignCenter)

        layout_b = QVBoxLayout()
        layout_b.setSpacing(0)
        layout_b.setContentsMargins(0, 0, 0, 0)
        layout_b.addWidget(self.container_b, stretch=1)
        layout_b.addWidget(container_b_colorbar, stretch=0)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addLayout(layout_b, stretch=0)
        main_layout.addLayout(layout_m, stretch=1)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        QTimer.singleShot(0, self._resize)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._resize()

    def _resize(self):
        width, height = self.container_m.width(), self.container_m.height()
        if width <= 0 or height <= 0:
            return

        if width / height > self._ratio:
            tmp_width = int(height * self._ratio)
            tmp_height = height
        else:
            tmp_width = width
            tmp_height = int(width / self._ratio)

        tmp_width = max(1, tmp_width)
        tmp_height = max(1, tmp_height)
        self.plot_m.setGeometry((width - tmp_width) // 2, (height - tmp_height) // 2, tmp_width, tmp_height)
        self.plot_m.resize(tmp_width, tmp_height)
        self.adjust_range()

    def set_ratio(self, ratio):
        self._ratio = ratio
        self._resize()

    def adjust_range(self):
        if self.expected_range is not None:
            self.canvas_m.setXRange(self.expected_range[0], self.expected_range[1], padding=0.)
            self.canvas_m.setYRange(self.expected_range[2], self.expected_range[3], padding=0.)

    def update_region(self, width, height, bg_desc):
        self.set_ratio(ratio=width / height)

        x_min, x_max = -width * MAP_PADDING, width * (1 + MAP_PADDING)
        y_min, y_max = -height * MAP_PADDING, height * (1 + MAP_PADDING)
        self.expected_range = (x_min, x_max, y_min, y_max)

        self.view_box_m.setLimits(
            xMin=x_min, xMax=x_max,
            yMin=y_min, yMax=y_max,
            maxXRange=x_max - x_min,
            maxYRange=y_max - y_min,
        )
        self.adjust_range()

        if bg_desc is not None:  # Need to set the background picture according to the given path
            self.canvas_m.showAxes(selection=False, showValues=False)
            self.canvas_m.showGrid(x=False, y=False)
            # np.flipud: invert the first axis (row axis) of the image nparray since the drawing Y axis points upwards
            # while the ImageFile Y axis points downwards
            bg_nparray = np.flipud(np.array(Image.open(bg_desc)))
            # axisOrder='row-major': pyqtgraph processes image as (column, row, ...) while Image processes image as
            # (row, column, ...)
            self.pic_bg.setImage(bg_nparray, axisOrder="row-major")
            self.pic_bg.setRect(x_min, y_min, x_max - x_min, y_max - y_min)
        else:
            self.pic_bg.clear()
            self.canvas_m.showAxes(selection=(True, True, True, True), showValues=(True, True, True, True))
            self.canvas_m.showGrid(x=True, y=True, alpha=0.1)

    def update_palette(self, mode):
        self.line_unhooked.setPen(pg.mkPen(PLOT_REQUEST_UNHOOKED_LINE_COLOR[mode], style=pg.QtCore.Qt.PenStyle.DotLine))
        self.line_hooked.setPen(
            pg.mkPen(PLOT_REQUEST_HOOKED_LINE_COLOR[mode], style=pg.QtCore.Qt.PenStyle.DashDotDotLine))
        self.line_focused.setPen(pg.mkPen(PLOT_REQUEST_FOCUSED_LINE_COLOR[mode], style=pg.QtCore.Qt.PenStyle.DashLine))

    def update_U_id(self, v):
        self.U_id = v
        self.update_map_color()

    def update_map_color(self):
        if self.plot_mode == "Global":
            self.scatter_U_Brush = PLOT_UAV_BRUSH_COLOR
            self.line_hooked.setAlpha(1.0, auto=False)
            self.line_focused.setAlpha(0, auto=False)
        elif self.plot_mode == "Focus":
            self.scatter_U_Brush = [PLOT_UAV_BRUSH_COLOR + "10" if i != self.U_id else PLOT_UAV_BRUSH_COLOR for i in
                                    range(len(self.U_list))]
            self.line_hooked.setAlpha(0.03, auto=False)
            self.line_focused.setAlpha(1, auto=False)

    def update_D(self, D_list):
        self.scatter_D.setData(pos=D_list)

    def update_U(self, U_list):
        """
        Update UAV positions, hooked states, battery bars and focus states
        """
        if U_list is None:
            return
        self.scatter_U.setData(pos=[(uav.x, uav.y) for uav in U_list], brush=self.scatter_U_Brush)
        self.U_list = U_list
        tmp_num = sum(1 for uav in U_list if uav.hooked_request is not None)
        self.line_hooked.setData(x=[e for uav in U_list if uav.hooked_request is not None for e in
                                    (uav.x, uav.hooked_request[0])],
                                 y=[e for uav in U_list if uav.hooked_request is not None for e in
                                    (uav.y, uav.hooked_request[1])],
                                 symbol=['o', 's'] * tmp_num,
                                 symbolSize=[PLOT_UAV_SIZE, PLOT_REQUEST_SIZE] * tmp_num,
                                 symbolBrush=[PLOT_UAV_BRUSH_COLOR, PLOT_REQUEST_D_BRUSH_COLOR] * tmp_num,
                                 )
        self.update_battery()
        self.update_focus()

    def update_R(self, R_dict):
        self.line_unhooked.setData(x=[e for v in R_dict.values() for e in (v["pk_x"], v["de_x"])],
                                   y=[e for v in R_dict.values() for e in (v["pk_y"], v["de_y"])],
                                   symbolBrush=[PLOT_REQUEST_P_BRUSH_COLOR, PLOT_REQUEST_D_BRUSH_COLOR] * len(R_dict),
                                   )

    def update_battery(self):
        uav_num = len(self.U_list)
        uav_battery_percent = [uav.energy / uav.energy_lim for uav in self.U_list]
        self.bar_b.setOpts(x0=0, y=[i + 0.5 for i in range(uav_num)], height=1.0,
                           width=uav_battery_percent,
                           brushes=PLOT_BAR_COLOR_MAP.map(uav_battery_percent, mode='qcolor')
                           )
        self.view_box_b.setLimits(
            xMin=0, xMax=1,
            yMin=0, yMax=uav_num,
            maxXRange=1,
            maxYRange=uav_num,
        )
        self.canvas_b.setRange(xRange=(0, 1), yRange=(0, uav_num), padding=0.)

    def update_focus(self):
        focus_x, focus_y = self.U_list[self.U_id].x, self.U_list[self.U_id].y
        tmp_D_x, tmp_D_y = self.scatter_D.getData()
        tmp_R_unhooked_x, tmp_R_unhooked_y = (e if e is not None else [] for e in
                                              self.line_unhooked.getOriginalDataset())
        tmp_R_unhooked_x, tmp_R_unhooked_y = tmp_R_unhooked_x[::2], tmp_R_unhooked_y[::2]
        if self.U_list[self.U_id].hooked_request is None:  # If the focused UAV doesn't have hooked request
            self.line_focused.setData(
                # Display lines that go from the focused UAV to depots and unhooked request pickup nodes
                x=[e for d in tmp_D_x for e in (focus_x, d)] + [e for d in tmp_R_unhooked_x for e in (focus_x, d)],
                y=[e for d in tmp_D_y for e in (focus_y, d)] + [e for d in tmp_R_unhooked_y for e in (focus_y, d)],
                symbol=['o'] * len(tmp_D_x) * 2 + ['o', 's'] * len(tmp_R_unhooked_x),
                symbolSize=[PLOT_UAV_SIZE, PLOT_DEPOT_SIZE] * len(tmp_D_x) + [PLOT_UAV_SIZE, PLOT_REQUEST_SIZE] * len(
                    tmp_R_unhooked_x),
                symbolBrush=[PLOT_UAV_BRUSH_COLOR, PLOT_DEPOT_BRUSH_COLOR] * len(tmp_D_x) + [PLOT_UAV_BRUSH_COLOR,
                                                                                             PLOT_REQUEST_P_BRUSH_COLOR] * len(
                    tmp_R_unhooked_x),
            )
        else:  # If the focused UAV has hooked request
            self.line_focused.setData(
                # Display lines that go from the focused UAV to depots and to hooked request delivery nodes
                x=[e for d in tmp_D_x for e in (focus_x, d)] + [focus_x, self.U_list[self.U_id].hooked_request[0]],
                y=[e for d in tmp_D_y for e in (focus_y, d)] + [focus_y, self.U_list[self.U_id].hooked_request[1]],
                symbol=['o'] * len(tmp_D_x) * 2 + ['o', 's'],
                symbolSize=[PLOT_UAV_SIZE, PLOT_DEPOT_SIZE] * len(tmp_D_x) + [PLOT_UAV_SIZE, PLOT_REQUEST_SIZE],
                symbolBrush=[PLOT_UAV_BRUSH_COLOR, PLOT_DEPOT_BRUSH_COLOR] * len(tmp_D_x) + [PLOT_UAV_BRUSH_COLOR,
                                                                                             PLOT_REQUEST_D_BRUSH_COLOR],
            )

    def update_plot(self, D_list=None, U_list=None, R_dict=None):
        if D_list is not None:
            self.update_D(D_list)  # Plot depot positions
        if R_dict is not None:
            self.update_R(R_dict)  # Plot Unhooked requests
        if U_list is not None:
            self.update_U(U_list)  # Plot UAV positions and hooked states

    def switch_mode(self, mode: str = "Global"):
        self.plot_mode = mode
        self.update_map_color()
        self.update_U(U_list=self.U_list)


class Window(QMainWindow):

    def __init__(self):
        super().__init__()

        MainWidget = QWidget()
        MainLayout = QHBoxLayout()
        MainWidget.setLayout(MainLayout)
        self.setCentralWidget(MainWidget)

        settings = QSettings(ORGANIZATION_NAME, APPLICATION_NAME)
        geometry = settings.value(GEOMETRY_NAME)
        window_state = settings.value(WINDOW_STATE_NAME)
        if geometry:
            self.restoreGeometry(geometry)
        if window_state:
            self.restoreState(window_state)
        self.setStatusBar(QStatusBar(self))
        self.setWindowTitle("ModularDPD")

        ML_l = QVBoxLayout()
        ML_l_d = QHBoxLayout()
        ML_l_d_l = QVBoxLayout()
        ML_l_d_l_d = QHBoxLayout()
        ML_l_d_r = QVBoxLayout()
        ML_r = QVBoxLayout()
        ML_r_u = QVBoxLayout()
        ML_r_m = QHBoxLayout()
        self.ML_r_u_u = QTabWidget()
        ML_r_u_u_tab1_widget = QWidget()
        ML_r_u_u_tab1 = QHBoxLayout(ML_r_u_u_tab1_widget)
        ML_r_u_u_tab2_widget = QWidget()
        ML_r_u_u_tab2 = QHBoxLayout(ML_r_u_u_tab2_widget)
        self.ML_r_u_u.addTab(ML_r_u_u_tab1_widget, "DIY Environment")
        self.ML_r_u_u.setTabToolTip(0, "Use DIY Simulated Environment")
        self.ML_r_u_u.addTab(ML_r_u_u_tab2_widget, "Dataset Environment")
        self.ML_r_u_u.setTabToolTip(1, "Use Dataset-based Environment")
        ML_r_u_d = QHBoxLayout()

        ML_r_u.addWidget(self.ML_r_u_u)
        ML_r_u.addLayout(ML_r_u_d)

        self.input_bound_w = QDoubleSpinBox()
        self.input_bound_w.setStatusTip("Set the map width")
        self.input_bound_w.setRange(1, 1e6)
        self.input_bound_w.setSingleStep(0.50)
        self.input_bound_w.setDecimals(2)
        self.input_bound_w.setValue(10000)

        self.input_bound_h = QDoubleSpinBox()
        self.input_bound_h.setStatusTip("Set the map height")
        self.input_bound_h.setRange(1, 1e6)
        self.input_bound_h.setSingleStep(0.50)
        self.input_bound_h.setDecimals(2)
        self.input_bound_h.setValue(10000)

        self.input_seed = QSpinBox()
        self.input_seed.setStatusTip("Set the random seed")
        self.input_seed.setRange(0, 10 ** 9)
        self.input_seed.setSingleStep(1)
        self.input_seed.setValue(7513)

        self.input_D_num = QSpinBox()
        self.input_D_num.setStatusTip("Set the depot number")
        self.input_D_num.setRange(1, 10 ** 6)
        self.input_D_num.setSingleStep(1)
        self.input_D_num.setValue(5)

        self.input_U_num = QSpinBox()
        self.input_U_num.setStatusTip("Set the UAV number")
        self.input_U_num.setRange(1, 10 ** 6)
        self.input_U_num.setSingleStep(1)
        self.input_U_num.setValue(50)

        self.input_U_type_num = QSpinBox()
        self.input_U_type_num.setStatusTip("Set the UAV type number")
        self.input_U_type_num.setRange(1, 10 ** 6)
        self.input_U_type_num.setSingleStep(1)
        self.input_U_type_num.setValue(1)

        self.input_R_density = QSpinBox()
        self.input_R_density.setStatusTip("Set the request density (maximum request number per timestep)")
        self.input_R_density.setRange(0, 1000)
        self.input_R_density.setSingleStep(1)
        self.input_R_density.setValue(10)

        ML_r_u_u_tab1.addWidget(QLabel("Map Width (Meter):"))
        ML_r_u_u_tab1.addWidget(self.input_bound_w)
        ML_r_u_u_tab1.addStretch(1)
        ML_r_u_u_tab1.addWidget(QLabel("Map Height (Meter):"))
        ML_r_u_u_tab1.addWidget(self.input_bound_h)
        ML_r_u_u_tab1.addStretch(1)
        ML_r_u_u_tab1.addWidget(QLabel("Request Density:"))
        ML_r_u_u_tab1.addWidget(self.input_R_density)

        self.label_dataset_path = QLabel("Instance File: N/A")
        self.dataset_instance_path = ""
        self.button_dataset_path = QPushButton("Choose instance file")
        self.button_dataset_path.setStatusTip("Select instance file in the system explorer")
        self.button_dataset_path.clicked.connect(self.instance_button_clicked)
        ML_r_u_u_tab2.addStretch(1)
        ML_r_u_u_tab2.addWidget(self.label_dataset_path)
        ML_r_u_u_tab2.addStretch(1)
        ML_r_u_u_tab2.addWidget(self.button_dataset_path)
        ML_r_u_u_tab2.addStretch(1)

        ML_r_u_d.addWidget(QLabel("Depot Number:"))
        ML_r_u_d.addWidget(self.input_D_num)
        ML_r_u_d.addStretch(1)
        ML_r_u_d.addWidget(QLabel("UAV Number:"))
        ML_r_u_d.addWidget(self.input_U_num)
        ML_r_u_d.addStretch(1)
        ML_r_u_d.addWidget(QLabel("UAV Type Number:"))
        ML_r_u_d.addWidget(self.input_U_type_num)
        ML_r_u_d.addStretch(1)
        ML_r_u_d.addWidget(QLabel("Random Seed:"))
        ML_r_u_d.addWidget(self.input_seed)

        MainLayout.addLayout(ML_l)
        MainLayout.addLayout(ML_r)

        self.data_queue = Queue()
        self.cmd_queue = Queue()

        self.dialog_start_block = None

        self.plot_graph_container = PlotGraphContainer()
        self.plot_mode = 0

        self.visual_U_id = QSpinBox()
        self.visual_U_id.setStatusTip("Set the UAV viewpoint ID (0 ~ (UAV number-1))")
        self.visual_U_id.setSingleStep(1)
        self.visual_U_id.valueChanged.connect(self.plot_graph_container.update_U_id)
        self.visual_U_id.setValue(0)
        self.visual_U_id.setReadOnly(True)
        self.visual_U_button_enter = QPushButton("Enter")
        self.visual_U_button_enter.setStatusTip("Enter the corresponding individual UAV viewpoint")
        self.visual_U_button_enter.setEnabled(False)
        self.visual_U_button_enter.clicked.connect(self.enter_button_clicked)
        self.visual_U_button_quit = QPushButton("Quit")
        self.visual_U_button_quit.setStatusTip("Quit the individual UAV viewpoint")
        self.visual_U_button_quit.setEnabled(False)
        self.visual_U_button_quit.clicked.connect(self.quit_button_clicked)
        ML_l_d_r.addWidget(self.visual_U_button_enter)
        ML_l_d_r.addWidget(self.visual_U_button_quit)

        self.label_timestep = QLabel("Time step:")
        self.label_timestep.setStatusTip("Format: Current time step/Request horizon/Environment maximum time step")
        self.label_timestep_t1 = None
        self.label_timestep_t2 = None
        ML_l_d_l_d.addWidget(QLabel("UAV viewpoint ID:"))
        ML_l_d_l_d.addWidget(self.visual_U_id)
        ML_l_d_l.addLayout(ML_l_d_l_d)
        ML_l_d_l.addWidget(self.label_timestep)

        ML_l_d.addLayout(ML_l_d_l)
        ML_l_d.addLayout(ML_l_d_r)

        ML_l.addWidget(self.plot_graph_container)
        ML_l.addLayout(ML_l_d)

        self.button_start = QPushButton("Start")
        self.button_start.setEnabled(True)
        self.button_start.setFlat(True)
        self.button_start.setStatusTip("Start Operating")
        self.button_start.clicked.connect(self.start_button_clicked)

        self.button_step = QPushButton("Step")
        self.button_step.setEnabled(False)
        self.button_step.setFlat(False)
        self.button_step.setStatusTip("Execute one time step")
        self.button_step.clicked.connect(self.step_button_clicked)

        self.button_auto_step_status = 0
        self.button_auto_step = QPushButton(AUTO_STEP_STATUS[self.button_auto_step_status]["text"])
        self.button_auto_step.setStatusTip(AUTO_STEP_STATUS[self.button_auto_step_status]["tip"])
        self.button_auto_step.setEnabled(False)
        self.button_auto_step.setFlat(False)
        self.button_auto_step.clicked.connect(self.auto_step_button_clicked)
        self.timer_auto_step = QTimer(self)
        self.timer_auto_step.setSingleShot(True)
        self.timer_auto_step.timeout.connect(self.step_button_clicked)

        ML_r_m.addWidget(self.button_step)
        ML_r_m.addWidget(self.button_auto_step)

        self.log = QTextEdit()
        self.log.setReadOnly(True)

        self.button_end = QPushButton("End")
        self.button_end.setEnabled(False)
        self.button_start.setFlat(True)
        self.button_end.setStatusTip("End Operating")
        self.button_end.clicked.connect(self.end_button_clicked)

        ML_r.addLayout(ML_r_u)
        ML_r.addWidget(self.button_start)
        ML_r.addLayout(ML_r_m)
        ML_r.addWidget(self.log)
        ML_r.addWidget(self.button_end)

        self.listener = Listener(self.data_queue)
        self.thread = QThread()
        self.listener.moveToThread(self.thread)
        self.thread.started.connect(self.listener.run)
        self.listener.received.connect(self.data_received)
        self.thread.start()

        self.process = Process(target=DPD_Env_process, args=(self.cmd_queue, self.data_queue))
        self.process.start()

    def get_init_input(self):
        if self.ML_r_u_u.currentIndex() == 0:
            tmp_dict = {
                "boundary_width": self.input_bound_w.value(),
                "boundary_height": self.input_bound_h.value(),
                "depot_num": self.input_D_num.value(),
                "uav_num": self.input_U_num.value(),
                "uav_type_num": self.input_U_type_num.value(),
                "seed": self.input_seed.value(),
                "request_density": self.input_R_density.value(),
            }
            return 0, tmp_dict
        elif self.ML_r_u_u.currentIndex() == 1:
            tmp_dict = {
                "depot_num": self.input_D_num.value(),
                "uav_num": self.input_U_num.value(),
                "uav_type_num": self.input_U_type_num.value(),
                "seed": self.input_seed.value(),
                "instance_path": self.dataset_instance_path
            }
            return 1, tmp_dict

    def data_received(self, item):
        desc, detail = item
        if desc == "Progress":
            finished, total = detail
            self.dialog_start_block.update_progress(finished, total)
        elif desc == "Initialized":
            (t, D_list, U_list, R_dict), width, height, bg_desc, self.label_timestep_t1, self.label_timestep_t2 = detail

            self.plot_graph_container.update_region(width, height, bg_desc)
            self.plot_graph_container.update_plot(D_list=D_list, U_list=U_list, R_dict=R_dict)

            self.label_timestep.setText(f"Time step: {t}/{self.label_timestep_t1}/{self.label_timestep_t2}")
            self.dialog_start_block.close()

            self.core_button_clicked()
            self.button_step.setEnabled(True)
            self.visual_U_id.setRange(0, self.input_U_num.value() - 1)
            self.visual_U_id.setValue(0)

            self.log.append("Environment Initialized")
        elif desc == "Terminated":
            if detail:
                self.log.append("Environment Terminated with every UAV back at some depot!")
            else:
                self.log.append("Environment Terminated with fallen UAVs!")
            self.end_button_clicked(verbose=False)
        elif desc == "Truncated":
            self.log.append(f"Environment Truncated (Maximum {detail} steps)!")
            self.end_button_clicked(verbose=False)
        elif desc == "Stepped":
            reward, (t, _, U_list, R_dict) = detail
            self.plot_graph_container.update_plot(U_list=U_list, R_dict=R_dict)
            self.label_timestep.setText(f"Time step: {t}/{self.label_timestep_t1}/{self.label_timestep_t2}")
            self.log.append("Environment Stepped")
            if self.button_auto_step_status == 1:
                self.timer_auto_step.start(1000)
        elif desc == "Error":
            self.log.append(detail)
        elif desc == "End":
            self.log.append(detail)

    def core_button_clicked(self):
        self.button_start.setEnabled(not self.button_start.isEnabled())
        self.button_auto_step.setEnabled(not self.button_auto_step.isEnabled())
        self.button_end.setEnabled(not self.button_end.isEnabled())
        self.input_bound_w.setReadOnly(not self.input_bound_w.isReadOnly())
        self.input_bound_h.setReadOnly(not self.input_bound_h.isReadOnly())
        self.input_seed.setReadOnly(not self.input_seed.isReadOnly())
        self.input_D_num.setReadOnly(not self.input_D_num.isReadOnly())
        self.input_U_num.setReadOnly(not self.input_U_num.isReadOnly())
        self.input_U_type_num.setReadOnly(not self.input_U_type_num.isReadOnly())
        self.input_R_density.setReadOnly(not self.input_R_density.isReadOnly())
        self.visual_U_id.setReadOnly(not self.visual_U_id.isReadOnly())
        self.visual_U_button_enter.setEnabled(not self.visual_U_button_enter.isEnabled())
        self.button_dataset_path.setEnabled(not self.button_dataset_path.isEnabled())

    def start_button_clicked(self):
        print("Start button clicked")
        if self.input_U_type_num.value() > self.input_U_num.value():
            v = QMessageBox.warning(self, "Warning", "UAV type number is greater than UAV number. Are you sure to continue?",
                                buttons=QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                                defaultButton=QMessageBox.StandardButton.Cancel)
            if v == QMessageBox.StandardButton.Cancel:
                return
        if self.ML_r_u_u.currentIndex() == 1:
            if self.dataset_instance_path == "":
                QMessageBox.critical(self, "Error", "Please select instance txt file first",
                                     buttons=QMessageBox.StandardButton.Ok)
                return
            if not bool(re.match(r'^[a-z]+-n\d+-\d+\.txt$', os.path.basename(self.dataset_instance_path))):
                QMessageBox.critical(self, "Error", "Please select correct instance file",
                                     buttons=QMessageBox.StandardButton.Ok)
                return

        self.plot_graph_container.update_palette(self.ML_r_u_u.currentIndex())
        self.plot_graph_container.switch_mode(mode="Global")
        self.dialog_start_block = BlockDialog(self, "Obtaining the background image", self.cmd_queue, self.data_queue)
        self.dialog_start_block.show()
        self.cmd_queue.put(("start", self.get_init_input()))

    def step_button_clicked(self):
        self.cmd_queue.put(("step", "NULL"))
        print("Step button clicked")

    def auto_step_button_clicked(self):
        self.button_auto_step_status = (self.button_auto_step_status + 1) % 2
        self.button_auto_step.setText(AUTO_STEP_STATUS[self.button_auto_step_status]["text"])
        self.button_auto_step.setStatusTip(AUTO_STEP_STATUS[self.button_auto_step_status]["tip"])
        self.button_step.setEnabled(bool(1 - self.button_auto_step_status))
        if self.button_auto_step_status == 1:
            self.cmd_queue.put(("step", "NULL"))
        else:
            self.timer_auto_step.stop()
        print("Auto step button clicked")

    def instance_button_clicked(self):
        settings = QSettings(ORGANIZATION_NAME, APPLICATION_NAME)
        last_path = settings.value(DATASET_PATH_NAME, "")
        path, _ = QFileDialog.getOpenFileName(self, caption="Select Instance File", directory=last_path,
                                              filter="Text files (*.txt)")
        if path:
            settings.setValue("datasetPath", path)
            self.dataset_instance_path = path
            self.label_dataset_path.setText(f"Instance Directory: {os.path.basename(path)}")
        print("Instance selection button clicked")

    def end_button_clicked(self, verbose=True):
        self.core_button_clicked()
        self.button_step.setEnabled(False)

        self.button_auto_step_status = 0
        self.button_auto_step.setText(AUTO_STEP_STATUS[self.button_auto_step_status]["text"])
        self.button_auto_step.setStatusTip(AUTO_STEP_STATUS[self.button_auto_step_status]["tip"])

        self.cmd_queue.put(("end", "NULL"))
        self.visual_U_button_quit.setEnabled(False)
        self.label_timestep.setText("Time step")
        if verbose:
            print("End button clicked")

    def enter_button_clicked(self):
        self.visual_U_button_quit.setEnabled(True)
        self.plot_graph_container.switch_mode(mode="Focus")
        print("Enter button clicked")

    def quit_button_clicked(self):
        self.visual_U_button_quit.setEnabled(False)
        self.plot_graph_container.switch_mode(mode="Global")
        print("Quit button clicked")

    def closeEvent(self, event):
        self.cmd_queue.put(("end", "NULL"))

        settings = QSettings(ORGANIZATION_NAME, APPLICATION_NAME)
        settings.setValue(GEOMETRY_NAME, self.saveGeometry())
        settings.setValue(WINDOW_STATE_NAME, self.saveState())

        if self.process.is_alive():
            self.process.terminate()
        event.accept()


if __name__ == '__main__':
    freeze_support()
    QLocale.setDefault(QLocale.c())
    app = QApplication([])
    w = Window()
    w.show()
    app.exec()
