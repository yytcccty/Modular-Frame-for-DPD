from PyQt6.QtWidgets import QMainWindow, QApplication, QVBoxLayout, QHBoxLayout, QWidget, QPushButton, QTextEdit, \
    QStatusBar
from PyQt6.QtCore import QThread, pyqtSignal, QObject
import pyqtgraph as pg
from multiprocessing import Process, Queue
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
        MainLayout.addLayout(ML_l)
        MainLayout.addLayout(ML_r)

        self.data_queue = Queue()
        self.cmd_queue = Queue()

        self.plot_graph = pg.PlotWidget()
        ML_l.addWidget(self.plot_graph)

        self.button_start = QPushButton("Start")
        self.button_start.setEnabled(True)
        self.button_start.setFlat(True)
        self.button_start.setStatusTip("Start Operating")
        self.button_start.clicked.connect(self.start_button_clicked)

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
        self.button_end.clicked.connect(self.end_button_clicked)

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

    def data_received(self, item):
        desc, detail = item
        if desc == "Initialized":
            self.log.append("Environment Initialized")
        elif desc == "Stepped":
            self.log.append("Environment Stepped")
        elif desc == "Error":
            self.log.append(detail)
        elif desc == "End":
            self.log.append(detail)

    def start_button_clicked(self):
        self.button_start.setEnabled(False)
        self.button_step.setEnabled(True)
        self.button_end.setEnabled(True)
        self.cmd_queue.put("start")

    def step_button_clicked(self):
        print("Step button clicked")
        self.cmd_queue.put("step")

    def end_button_clicked(self):
        self.button_start.setEnabled(True)
        self.button_step.setEnabled(False)
        self.button_end.setEnabled(False)
        self.cmd_queue.put("end")

    def closeEvent(self, event):
        self.cmd_queue.put("end")

        if self.process.is_alive():
            self.process.terminate()
        event.accept()


if __name__ == '__main__':
    app = QApplication([])
    w = Window()
    w.show()
    app.exec()
