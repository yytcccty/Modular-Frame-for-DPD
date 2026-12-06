import random

import numpy as np

class UAV:
    def __init__(self, init_cord, uav_type):
        self.x_init = init_cord[0] # UAV init x-coordinate
        self.y_init = init_cord[1] # UAV init y-coordinate

        self.x = init_cord[0]  # UAV x-coordinate
        self.y = init_cord[1]  # UAV y-coordinate

        self.velocity = uav_type[0] # UAV velocity (a constant)
        self.energy = uav_type[1]   # UAV battery (expressed as remaining capable flight distance)

class Request:
    def __init__(self, id, pk_cord, pk_ddl, de_cord, de_ddl):
        self.id = id



class Env:
    def __init__(self, boundary_width=10., boundary_height=10., depot_num=5, uav_num=50, uav_model=None, car_num=3, seed=42, request_density=10, ):

        self.B = boundary_width
        self.H = boundary_height

        self.D_num = depot_num
        self.D_list = []

        self.U_num = uav_num
        self.uav_type = [(0.1, 3), (0.2, 5), (0.3, 4)] if uav_model is None else uav_model
        self.uav_num = [50,] if uav_num is None else uav_num
        self.U_type_num = len(self.uav_type)
        self.U_list = []

        self.C_num = car_num
        self.C_list = []

        self.rng = np.random.default_rng(seed)
        self.R_density = request_density

        self.R_init_num = self.rng.integers(0, self.R_density, endpoint=True)
        self.R_active = []

        self.t=0

        ####################################

        self.D_list = [(self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H)) for _ in
                       range(self.D_num)]  # Generate depots

        # Divide UAVs of different models into different depots randomly
        tmp = self.D_num * self.U_type_num
        weights = [self.rng.random() for _ in range(tmp)]
        s = sum(weights)
        divide = [int(self.U_num * i/s) for i in weights]
        rem = tmp - sum(divide)
        for _ in range(rem):
            divide[self.rng.integers(0, tmp)] += 1
        divide = [divide[i*self.U_type_num:(i+1)*self.U_type_num] for i in range(self.D_num)]

        self.U_list = [UAV(self.D_list[i], self.uav_type[j]) for i in range(self.D_num) for j in range(self.U_type_num)]




        for i in range(self.R_init_num):
            pk_cord = (self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H))
            de_cord = (self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H))
            pk_ddl = self.rng.integers(self.t + , self.t + )
            de_ddl = pk_ddl +



    def reset(self):



    def step(self):
        pass



if __name__ == '__main__':
    pass

