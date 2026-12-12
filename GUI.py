from PyQt6.QtWidgets import QMainWindow, QApplication, QVBoxLayout, QHBoxLayout, QWidget, QPushButton, QTextEdit, \
    QStatusBar, QDoubleSpinBox, QSpinBox, QLabel
from PyQt6.QtCore import QThread, pyqtSignal, QObject
import pyqtgraph as pg
from multiprocessing import Process, Queue, freeze_support
from ENV import DPD_Env_process


class Listener(QObject):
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


class Window(QMainWindow):

    def __init__(self):
        super().__init__()

        MainWidget = QWidget()
        MainLayout = QHBoxLayout()
        MainWidget.setLayout(MainLayout)
        self.setCentralWidget(MainWidget)
        self.setStatusBar(QStatusBar(self))
        self.setWindowTitle("ModularDPD")

        ML_l = QVBoxLayout()
        ML_r = QVBoxLayout()
        ML_r_u = QVBoxLayout()
        ML_r_u_u = QHBoxLayout()
        ML_r_u_d = QHBoxLayout()
        ML_r_u.addLayout(ML_r_u_u)
        ML_r_u.addLayout(ML_r_u_d)

        self.input_bound_w = QDoubleSpinBox()
        self.input_bound_w.setRange(1, 1e6)
        self.input_bound_w.setSingleStep(0.50)
        self.input_bound_w.setDecimals(2)
        self.input_bound_w.setValue(10)

        self.input_bound_h = QDoubleSpinBox()
        self.input_bound_h.setRange(1, 1e6)
        self.input_bound_h.setSingleStep(0.50)
        self.input_bound_h.setDecimals(2)
        self.input_bound_h.setValue(10)

        self.input_seed = QSpinBox()
        self.input_seed.setRange(0, 10**9)
        self.input_seed.setSingleStep(1)
        self.input_seed.setValue(42)

        ML_r_u_u.addWidget(QLabel("Map Width:"))
        ML_r_u_u.addWidget(self.input_bound_w)
        ML_r_u_u.addWidget(QLabel("Map Height:"))
        ML_r_u_u.addWidget(self.input_bound_h)
        ML_r_u_u.addWidget(QLabel("Random Seed:"))
        ML_r_u_u.addWidget(self.input_seed)

        self.input_D_num = QSpinBox()
        self.input_D_num.setRange(1, 10**6)
        self.input_D_num.setSingleStep(1)
        self.input_D_num.setValue(5)

        self.input_U_num = QSpinBox()
        self.input_U_num.setRange(1, 10**6)
        self.input_U_num.setSingleStep(1)
        self.input_U_num.setValue(50)

        self.input_R_density = QSpinBox()
        self.input_R_density.setRange(0, 1000)
        self.input_R_density.setSingleStep(1)
        self.input_R_density.setValue(10)

        ML_r_u_d.addWidget(QLabel("Depot Number:"))
        ML_r_u_d.addWidget(self.input_D_num)
        ML_r_u_d.addWidget(QLabel("UAV Number:"))
        ML_r_u_d.addWidget(self.input_U_num)
        ML_r_u_d.addWidget(QLabel("Request Density:"))
        ML_r_u_d.addWidget(self.input_R_density)

        MainLayout.addLayout(ML_l)
        MainLayout.addLayout(ML_r)

        self.data_queue = Queue()
        self.cmd_queue = Queue()

        self.plot_graph = pg.GraphicsLayoutWidget(show=True)
        self.plot_graph.setBackground("w")
        ML_l.addWidget(self.plot_graph)

        self.scatter = self.plot_graph.addPlot()
        self.scatter_D = pg.ScatterPlotItem(size=10, pen=pg.mkPen(color="#EE7332"), brush=pg.mkBrush("#FFD193"))
        self.scatter_U = pg.ScatterPlotItem(size=15, pen=pg.mkPen(color="b"))
        self.scatter_R = pg.ScatterPlotItem(size=10, pen=pg.mkPen(color="y"))
        self.scatter.addItem(self.scatter_D)
        self.scatter.addItem(self.scatter_U)
        self.scatter.addItem(self.scatter_R)

        self.button_start = QPushButton("Start")
        self.button_start.setEnabled(True)
        self.button_start.setFlat(True)
        self.button_start.setStatusTip("Start Operating")
        self.button_start.clicked.connect(self.core_button_clicked)
        self.button_start.clicked.connect(lambda : self.cmd_queue.put(("start", self.get_init_input())))

        self.button_step = QPushButton("Step")
        self.button_step.setEnabled(False)
        self.button_step.setFlat(True)
        self.button_step.setStatusTip("Execute one time step")
        self.button_step.clicked.connect(self.step_button_clicked)

        self.log = QTextEdit()
        self.log.setReadOnly(True)

        self.button_end = QPushButton("End")
        self.button_end.setEnabled(False)
        self.button_start.setFlat(True)
        self.button_end.setStatusTip("End Operating")
        self.button_end.clicked.connect(self.core_button_clicked)
        self.button_end.clicked.connect(lambda : self.cmd_queue.put(("end", "NULL")))

        ML_r.addLayout(ML_r_u)
        ML_r.addWidget(self.button_start)
        ML_r.addWidget(self.button_step)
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
        tmp_dict = {
            "boundary_width": self.input_bound_w.value(),
            "boundary_height": self.input_bound_h.value(),
            "depot_num": self.input_D_num.value(),
            "uav_num": self.input_U_num.value(),
            "seed": self.input_seed.value(),
            "request_density": self.input_R_density.value(),
        }
        return tmp_dict

    def data_received(self, item):
        desc, detail = item
        if desc == "Initialized":
            t, D_list, U_list, R_dict = detail
            self.scatter_D.setData(pos=D_list)
            brushes_U = [pg.mkBrush("#91D9FF") if uav.hooked_request is None else pg.mkBrush("b") for uav in U_list]
            self.scatter_U.setData(pos=[(uav.x, uav.y) for uav in U_list], brush=brushes_U)

            self.scatter_R.setData(pos=[(v["pk_x"],v["pk_y"])] for k,v in R_dict.items())
            self.log.append("Environment Initialized")

        elif desc == "Stepped":
            self.log.append("Environment Stepped")
        elif desc == "Error":
            self.log.append(detail)
        elif desc == "End":
            self.log.append(detail)

    def core_button_clicked(self):
        self.button_start.setEnabled(not self.button_start.isEnabled())
        self.button_step.setEnabled(not self.button_step.isEnabled())
        self.button_end.setEnabled(not self.button_end.isEnabled())
        self.input_bound_w.setReadOnly(not self.input_bound_w.isReadOnly())
        self.input_bound_h.setReadOnly(not self.input_bound_h.isReadOnly())
        self.input_seed.setReadOnly(not self.input_seed.isReadOnly())
        self.input_D_num.setReadOnly(not self.input_D_num.isReadOnly())
        self.input_U_num.setReadOnly(not self.input_U_num.isReadOnly())
        self.input_R_density.setReadOnly(not self.input_R_density.isReadOnly())

    def step_button_clicked(self):
        print("Step button clicked")
        self.cmd_queue.put(("step", "NULL"))


    def closeEvent(self, event):
        self.cmd_queue.put(("end", "NULL"))

        if self.process.is_alive():
            self.process.terminate()
        event.accept()


if __name__ == '__main__':
    freeze_support()
    app = QApplication([])
    w = Window()
    w.show()
    app.exec()
