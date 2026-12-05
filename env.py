
import numpy as np

class UAV:
    def __init__(self, id, coordinate, velocity=0.1):
        self.id = id    # UAV identity
        self.velocity = velocity # UAV velocity
        self.x = coordinate[0]  # UAV x-coordinate
        self.y = coordinate[1]  # UAV y-coordinate

class Request:
    def __init__(self, id, pk_cord, pk_ddl, de_cord, de_ddl):
        self.id = id



class Env:
    def __init__(self, boundary_width=10., boundary_height=10., depot_num=4, uav_num=10, car_num=3, seed=42, request_density=20,):
        self.B = boundary_width
        self.H = boundary_height

        self.D_num = depot_num
        self.D_list = []

        self.U_num = uav_num
        self.U_list = []

        self.C_num = car_num
        self.C_list = []

        self.rng = np.random.default_rng(seed)
        self.R_density = request_density

        self.R_init_num = self.rng.integers(0, self.R_density + 1)
        self.R_list_init = []
        self.R_id = self.R_init_num

        self.t=0



    def reset(self):
        self.D_list = [(self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H)) for _ in range(self.D_num)]   # Generate depots

        self.U_list = [UAV(i, self.D_list[self.rng.integers(0, self.D_num)]) for i in range(self.U_num)]    # UAV id starts from 0

        for i in range(self.R_init_num):
            pk_cord = (self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H))
            de_cord = (self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H))
            pk_ddl = self.t +
            de_ddl = pk_ddl +


    def step(self):
        pass



if __name__ == '__main__':
    pass

