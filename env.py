
import numpy as np

class Env():
    def __init__(self, boundary_width, boundary_height, uav_num, depot_num, car_num, request_num, T_step):
        self.B = boundary_width
        self.H = boundary_height

        self.U_num = uav_num
        self.U_list = []

        self.D_num = depot_num
        self.D_list = []

        self.C_num = car_num
        self.C_list = []

        self.R_num = request_num
        self.R_list = []

        self.T_num = T_step
        self.t=0

    def reset(self):
        pass

    def step(self):
        pass



if __name__ == '__main__':
    pass

