import math
import numpy as np


class UAV:
    def __init__(self, init_cord, uav_type):
        self.x_init = init_cord[0]  # UAV initial x-coordinate
        self.y_init = init_cord[1]  # UAV initial y-coordinate

        self.x = init_cord[0]  # UAV current x-coordinate
        self.y = init_cord[1]  # UAV current y-coordinate

        self.velocity = uav_type[0]  # UAV velocity (a constant)
        self.energy_lim = uav_type[1]  # UAV energy capacity (expressed as total capable flight time)
        self.energy = self.energy_lim  # UAV current energy level (expressed as remaining capable flight time)

        self.hooked_request = None  # The request that UAV has served its pickup point
        self.destination = None  # The x,y coordinate of destination
        self.destination_type = None  # The type of the destination (None: waiting assignment, 0:depot, 1: pickup node, 2: delivery node)

    def reset(self):
        self.x = self.x_init  # UAV x-coordinate reset
        self.y = self.y_init  # UAV y-coordinate reset
        self.energy = self.energy_lim  # UAV energy level reset
        self.hooked_request = None  # UAV-request link reset
        self.destination = None  # UAV destination reset
        self.destination_type = None  # UAV destination type reset


class Env:
    def __init__(self, boundary_width=10., boundary_height=10., depot_num=5, uav_num=50, uav_model=None, car_num=3,
                 seed=42, request_density=10, ):

        self.B = boundary_width
        self.H = boundary_height

        self.D_num = depot_num
        self.D_list = []

        self.U_num = uav_num
        self.U_model = [(0.2, 30), (0.4, 25), (0.6, 20)] if uav_model is None else uav_model
        self.U_max_speed = float(max(a for a, b in self.U_model))
        self.U_min_speed = float(min(a for a, b in self.U_model))
        self.U_model_num = len(self.U_model)
        self.U_list = []

        self.C_num = car_num
        self.C_list = []

        self.rng = np.random.default_rng(seed)

        self.R_density = request_density
        self.R_init_num = self.rng.integers(0, self.R_density, endpoint=True)
        self.R_init_list = []
        self.R_active = []

        self.t = 0

        ####################################
        # Initialize depot location
        self.D_list = [(self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H)) for _ in
                       range(self.D_num)]

        # Initialize UAVs
        # Divide UAVs of different models into different depots randomly
        tmp = self.D_num * self.U_model_num  # Different categories
        weights = [self.rng.random() for _ in range(tmp)]
        s = sum(weights)
        divide = [int(self.U_num * i / s) for i in weights]
        rem = tmp - sum(divide)
        for _ in range(rem):
            divide[self.rng.integers(0, tmp)] += 1
        divide = [divide[i * self.U_model_num:(i + 1) * self.U_model_num] for i in range(self.D_num)]

        self.U_list.extend([UAV(self.D_list[i], self.U_model[j])] * divide[i][j] for i in range(self.D_num) for j in
                           range(self.U_model_num))

        # Initial request generation
        self.R_init_list.extend(self.gen_request(self.R_init_num))
        self.R_active.extend(self.R_init_list)

    def gen_request(self, num):
        req_list = []
        for _ in range(num):
            pk_cord = (self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H))  # Pickup point location
            de_cord = (self.rng.uniform(0.0, self.B), self.rng.uniform(0.0, self.H))  # Delivery point location
            travel_dist = math.hypot(pk_cord[0] - de_cord[0],
                                     pk_cord[1] - de_cord[1])  # Distance between pickup and delivery point
            pk_start = self.rng.integers(self.t + 15, self.t + 25)  # Pickup time window start time
            pk_ddl = pk_start + self.rng.integers(15, 25)  # Pickup time window end time

            earliest = pk_start + math.floor(
                travel_dist / self.U_max_speed)  # Earliest arrival time at delivery point theoretically
            latest = pk_ddl + math.ceil(
                travel_dist / self.U_min_speed)  # Latest arrival time at delivery point theoretically
            tmp = self.rng.integers(earliest + 1, latest - 1)
            de_start = self.rng.integers(earliest, tmp)  # Delivery time window start time
            de_ddl = self.rng.integers(tmp, latest)  # Delivery time window end time
            # Request format: (x_pickup,y_pickup,e_pickup,l_pickup,x_delivery,y_x_delivery,e_x_delivery,l_x_delivery)
            req_list.append((pk_cord[0], pk_cord[1], pk_start, pk_ddl, de_cord[0], de_cord[1], de_start, de_ddl))
        return req_list

    def reset(self):
        for uav in self.U_list:  # Reset UAVs
            uav.reset()
        self.R_active = self.R_init_list  # Reset requests
        self.t = 0  # Reset time step

    def step(self):
        for uav in self.U_list:
            if uav.destination is not None:  # If UAV is operating
                if uav.energy > 0:  # If UAV still has energy
                    dx, dy = uav.destination[0] - uav.x, uav.destination[1] - uav.y
                    rem_dist = math.hypot(dx, dy)
                    if rem_dist <= uav.velocity:  # If UAV arrives at its destination
                        uav.x, uav.y = uav.destination[0], uav.destination[1]   # Update coordinate
                        if uav.destination_type == 0:   # If arrives at depot
                            uav.energy = uav.energy_lim # Energy replenished
                        elif uav.destination_type == 1: # If arrives at a pickup depot
                            #   Add the request to list going to be inactivated
                            #   Hook the corresponding request

                        else:


                    else:  # Advances at the destination
                        uav.x += uav.velocity * dx / rem_dist
                        uav.y += uav.velocity * dy / rem_dist

                    uav.energy -= 1
                else:   # If UAV is drained
                    pass



if __name__ == '__main__':
    pass
