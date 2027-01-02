import math
from queue import Empty
import numpy as np
import os
import requests
from io import BytesIO
from PIL import Image
from multiprocessing import Queue
from typing import Optional

from scipy.cluster.vq import kmeans2

MAP_PADDING = 0.05  # Padding value of the map drawing
EARTH_RADIUS = 6371000  # Earth radius in meters


def get_bg_pic(lon_min: float, lon_max: float, lat_min: float, lat_max: float, cmd_queue: Optional[Queue] = None,
               data_queue: Optional[Queue] = None, zoom: int = 14):
    """
    Get the background picture
    :param lon_min: Minimum longitude of the map (in degree)
    :param lon_max: Maximum longitude of the map (in degree)
    :param lat_min: Minimum latitude of the map (in degree)
    :param lat_max: Maximum latitude of the map (in degree)
    :param cmd_queue: Queue that receives commands
    :param data_queue: Queue that sends data
    :param zoom: Mercator map resolution parameter
    :return: System path of the background picture
    """
    dir_path = f"./Images/Background/MapPic/z{zoom}"  # Background picture storage directory
    os.makedirs(dir_path, exist_ok=True)  # Make sure the directory exists
    # The map geography scope considering padding
    map_min_lon = lon_min - (lon_max - lon_min) * MAP_PADDING
    map_max_lon = lon_max + (lon_max - lon_min) * MAP_PADDING
    map_min_lat = lat_min - (lat_max - lat_min) * MAP_PADDING
    map_max_lat = lat_max + (lat_max - lat_min) * MAP_PADDING
    # The file name of the background picture
    file_name = f"{map_min_lon:.6f}_{map_max_lon:.6f}_{map_min_lat:.6f}_{map_max_lat:.6f}".replace(".", "p") + ".png"
    pic_path = os.path.join(dir_path, file_name)

    if not os.path.exists(pic_path):  # If no cached area picture
        tile_res = 256  # Service provider standard
        lat_min_rad = math.radians(lat_min)
        lat_max_rad = math.radians(lat_max)
        res = 2 ** zoom  # Resolution is (res * res)
        lon_min_index = int((lon_min + 180) / 360 * res)  # Index of tiles of the min longitude
        lon_max_index = int((lon_max + 180) / 360 * res)  # Index of tiles of the max longitude
        # Index of tiles of the min and the max latitude based on Mercator projection
        # In Mercator projection, y starts from near the North Pole to near the South Pole, which is contrary to latitude
        lat_min_index = int((1.0 - (math.asinh(math.tan(lat_max_rad))) / math.pi) / 2 * res)
        lat_max_index = int((1.0 - (math.asinh(math.tan(lat_min_rad))) / math.pi) / 2 * res)

        # Each tile has (256 * 256) resolution in the background picture
        pic = Image.new("RGB", ((lon_max_index - lon_min_index + 1) * tile_res,
                                (lat_max_index - lat_min_index + 1) * tile_res))

        for x in range(lon_min_index, lon_max_index + 1):
            for y in range(lat_min_index, lat_max_index + 1):
                if cmd_queue is not None:  # If in APP mode
                    try:
                        (received, data) = cmd_queue.get_nowait()
                        if received == "cancel":  # If received the cancel command
                            return None
                    except Empty:
                        pass

                print(f"Getting tile of {x - lon_min_index}/{lon_max_index - lon_min_index},"
                      f"{y - lat_min_index}/{lat_max_index - lat_min_index}")
                piece = get_tile(zoom, x, y)
                pic.paste(piece, ((x - lon_min_index) * tile_res, (y - lat_min_index) * tile_res))

            if data_queue is not None:  # If in APP mode
                data_queue.put(
                    ("Progress", (x - lon_min_index + 1, lon_max_index - lon_min_index + 1)))  # Sends the progress

        pic.save(pic_path)

    return pic_path


def get_tile(zoom, x, y):
    """
    Get the tile at a zoom level from Esri (www.esri.com)
    :param zoom: Mercator map resolution parameter
    :param x: X-index of the tile
    :param y: Y-index of the tile
    :return:
    """
    dir_path = f"./Images/Background/TilePic/z{zoom}"  # Tile picture storage directory
    os.makedirs(dir_path, exist_ok=True)  # Make sure the directory exists
    tile_path = os.path.join(dir_path, f"x{x}y{y}.png")  # The path of the request tile picture
    if os.path.exists(tile_path):
        return Image.open(tile_path)

    # ArcGIS server URL
    source_URL = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{zoom}/{y}/{x}"
    my_header = {"User-Agent": "AcademicFigureDrawing (26032379r@connect.polyu.hk)"}
    print(f"Getting tile at {source_URL}...")
    resp = requests.get(source_URL, headers=my_header, timeout=15)  # Request tile pictures from ArcGIS server
    resp.raise_for_status()
    tile_pic = Image.open(BytesIO(resp.content))
    tile_pic.save(tile_path)  # Save the tile picture
    return tile_pic


class UAV:
    def __init__(self, init_cord: tuple[float, float], uav_para: tuple[float, float]):
        """
        UAV parameter initialization :param init_cord: Initial coordinates of UAV (at some depot) expressed as (x,y)
        :param uav_para: UAV parameter (velocity, energy_lim). Velocity unit: meter/minute. Energy limit is equal
            to capable flying minutes with full battery, but the consumption per "step" is random
        """
        self.x_init = init_cord[0]  # UAV initial x-coordinate
        self.y_init = init_cord[1]  # UAV initial y-coordinate

        self.x = init_cord[0]  # UAV current x-coordinate
        self.y = init_cord[1]  # UAV current y-coordinate

        self.velocity = uav_para[0]  # UAV velocity (a constant float) (unit: meter / minute)
        self.energy_lim = uav_para[1]  # UAV energy capacity (unit: energy unit)
        self.energy = self.energy_lim  # UAV current energy level (unit: energy unit)

        self.hooked_request = None  # The request that UAV has served its pickup point (None: not hooked; (x,y): delivery point coordinate)
        self.at_depot = True  # "True" if UAV is currently at some depot, "False" otherwise
        self.is_terminated = False  # "True" if UAV runs out of energy before arriving at some depot, "False" otherwise

    def reset(self):
        """
        Reset the UAV status
        """
        self.x = self.x_init  # UAV x-coordinate reset
        self.y = self.y_init  # UAV y-coordinate reset
        self.energy = self.energy_lim  # UAV energy level reset
        self.hooked_request = None  # UAV-request link reset
        self.at_depot = True  # UAV at depot flag reset
        self.is_terminated = False  # UAV termination flag reset


class DIY_Env:
    def __init__(self, boundary_width: float = 10000., boundary_height: float = 10000., depot_num: int = 5,
                 uav_num: int = 50, uav_type_num: int = 1, seed: int = 7513, request_density: int = 10, ):
        """
        Environment initialization. A rectangle area.
        :param boundary_width: X range [0., boundary_width] in meters
        :param boundary_height: Y range [0., boundary_height] in meters
        :param depot_num: The number of depots
        :param uav_num: The number of UAVs
        :param uav_type_num: The number of UAV types
        :param seed: Random seed
        :param request_density: Maximum number of new requests per time step
        """
        self.W = float(boundary_width)
        self.H = float(boundary_height)

        self.D_num = depot_num
        self.D_list = []

        self.U_num = uav_num
        self.U_type_num = uav_type_num
        self.U_max_speed = None
        self.U_min_speed = None
        self.U_list = []

        self.rng = np.random.default_rng(seed)
        self.t = 0  # Environment timestep
        self.horizon_R = 525600  # The latest deadline of requests
        self.T_trunc = 525600  # Environment maximum timestep in minutes (used for truncation determination)

        self.R_density = request_density
        self.R_init_num = None  # Initial request number
        self.R_id = 0  # Provide id for newly generated request
        self.R_init_dict = dict()  # Initial request dict
        self.R_possible_dict = dict()  # Possible request dict (pickup and delivery point deadlines later than now)
        self.R_unhooked_dict = dict()  # Unhooked request dict (possible and pickup point unsatisfied)

        self.bg_pic_path = None  # Mark the background picture path

        # Initialization
        self.init_env()

        ####################################
        # Reward shaping parameters
        # Waiting construction
        pass
        ####################################

    def init_env(self):
        """
        Initialize three fundamental parts in environment: Request, Depot and UAV
        """
        self.init_depot()  # Depot initialization
        self.init_UAV()  # UAV initialization
        self.init_request()  # Request initialization

    def init_request(self):
        """
        Initialize three request-related dicts: Initial request dict, Possible request dict and Unhooked request dict
        """
        self.R_init_num = self.rng.integers(0, self.R_density, endpoint=True)  # Initial request number
        # Initial request generation
        self.R_init_dict = {i: self.gen_request() for i in range(self.R_init_num)}
        self.R_id = self.R_init_num  # Update R_id
        # Initially, possible requests and unhooked requests are initial requests
        self.R_possible_dict = self.R_init_dict
        self.R_unhooked_dict = self.R_init_dict

    def init_depot(self):
        """
        Initialize depot location
        """
        self.D_list.extend([(self.rng.uniform(0.0, self.W), self.rng.uniform(0.0, self.H)) for _ in
                            range(self.D_num)])

    def init_UAV(self):
        """
        Initialize UAV instances (determining their locations according to depot locations and UAV types)
        """

        U_model = []
        for _ in range(self.U_type_num):  # Generate UAV model parameters randomly
            vel = np.clip(self.rng.normal(loc=780, scale=60), 660, 900)  # Speed in m/min
            energy_lim = np.clip(self.rng.normal(loc=22, scale=5), 15, 35)  # Capable flying time in minutes
            U_model.append((vel, energy_lim))

        self.U_max_speed = float(max(a for a, b in U_model))
        self.U_min_speed = float(min(a for a, b in U_model))

        # Divide UAVs of different models into different depots randomly
        tmp = self.D_num * self.U_type_num  # Different categories
        weights = [self.rng.random() for _ in range(tmp)]  # Assign weights for each category
        s = sum(weights)  # Total weight
        divide = [int(self.U_num * i / s) for i in weights]  # UAV number of each category
        rem = self.U_num - sum(divide)  # Undistributed UAV number (from rounding possibly)
        for _ in range(rem):
            divide[self.rng.integers(0, tmp)] += 1  # Distribute them randomly
        # reshape from 1-D to 2-D (self.D_num * self.U_model_num)
        divide = [divide[i * self.U_type_num:(i + 1) * self.U_type_num] for i in range(self.D_num)]

        for i in range(self.D_num):
            for j in range(self.U_type_num):
                self.U_list.extend([UAV(self.D_list[i], U_model[j])] * divide[i][j])  # Generate UAV instance list

    def gen_request(self) -> dict:
        """Generate one new request

        Returns:

            A dict which has the following key-value pairs

            ("pk_x" -> pickup x coordinate) ("pk_y" -> pickup y coordinate)

            ("pk_start" -> pickup time window start) ("pk_y" -> pickup time window end)

            ("de_x" -> delivery x coordinate) ("de_y" -> delivery y coordinate)

            ("de_start" -> delivery time window start) ("de_y" -> delivery time window end)
        """
        pk_cord = (self.rng.uniform(0.0, self.W), self.rng.uniform(0.0, self.H))  # Pickup point location
        de_cord = (self.rng.uniform(0.0, self.W), self.rng.uniform(0.0, self.H))  # Delivery point location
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
        tmp = {"pk_x": pk_cord[0], "pk_y": pk_cord[1], "pk_start": pk_start, "pk_ddl": pk_ddl,
               "de_x": de_cord[0], "de_y": de_cord[1], "de_start": de_start, "de_ddl": de_ddl}

        return tmp

    @property
    def state(self) -> tuple[int, list[tuple[float, float]], list[UAV], dict[int, dict[str, float | int]]]:
        """
        Get the current environment State
        :return: (current time step, depot info, UAV info, unhooked request info)
        """
        return self.t, self.D_list, self.U_list, self.R_unhooked_dict

    @property
    def check_terminated(self):
        """
        Check if the environment is terminated
        :return: bool, True if all UAVs are terminated and False otherwise
        """
        return all(uav.is_terminated for uav in self.U_list)

    @property
    def U_are_all_home(self):
        """
        Check if all UAVs are at some depot
        :return: bool, True if all UAVs are at some depot and False otherwise
        """
        return all(uav.at_depot for uav in self.U_list)

    def reset(self):
        """
        Reset the environment
        :return: Environmental initial state
        """
        for uav in self.U_list:  # Reset UAVs
            uav.reset()

        self.R_possible_dict = self.R_init_dict  # Reset possible requests
        self.R_unhooked_dict = self.R_init_dict  # Reset unhooked requests
        self.R_id = self.R_init_num  # Reset request id
        self.t = 0  # Reset time step

        return self.state

    def step(self, A_list: list):
        """
        Maintain environment State based on agent actions
        :param A_list: A_list[i]=(x,y,type,id), the i-th UAV action, "(x,y)" is the destination coordination, "type" is the destination type, (0: stay unmoved, 1:depot, 2: pickup node, 3: delivery node), "id" is the key in request dict if "type" is 2 or 3
        :return: rewards, next state, is_truncated, is_terminated
        """
        ###############
        reward = 0.  # Reward
        pass
        ###############
        self.t += 1  # Time step incremented by 1

        hooked_request_id_set = set()  # Recode hooked request ids in this time step
        finished_request_id_set = set()  # Record finished request ids in this time step

        # Update UAVs status based on Action list
        for uav, (dest_x, dest_y, dest_type, req_id) in zip(self.U_list, A_list):
            if uav.is_terminated:  # If the UAV is paralysed
                continue
            expected_energy_consumed = (
                max(0., self.rng.normal(loc=1.0, scale=0.1)))  # The probabilistic energy consumption if needed
            if dest_type == 0:  # If told to stay
                if not uav.at_depot:  # If told to stay in the air
                    # (uav.x, uav.y): Coordination remains unchanged
                    if uav.energy >= expected_energy_consumed:  # If remaining energy is sufficient
                        uav.energy -= expected_energy_consumed  # Consume the quantity
                        # uav.hooked_request: hooked request remains unchanged
                        # uav.at_depot: At-depot state remains unchanged (though must be False)
                    else:  # If remaining energy is depleted
                        ##############
                        # Reward? Done?
                        pass
                        ##############
                        #   (uav.x, uav.y): Coordination remains unchanged
                        uav.energy = 0.  # Set energy to the minimum
                        #   uav.hooked_request: Hooked request remains unchanged
                        #   uav.at_depot: At-depot state remains unchanged (though must be False)

                else:  # If told to stay at some depot
                    #   (uav.x, uav.y): Coordination remains unchanged
                    #   uav.energy:  Energy remains unchanged
                    #   uav.hooked_request: Hooked request remains unchanged
                    #   uav.at_depot: At-depot state remains unchanged (though must be True)
                    pass

            else:  # If assigned a destination
                if uav.energy < expected_energy_consumed:  # If UAV energy depleted
                    ##############
                    # Reward? Done?
                    pass
                    ##############
                    #   (uav.x, uav.y): ?
                    uav.energy = 0.  # Set energy to the minimum
                    #   uav.hooked_request: Hooked request remains unchanged
                    #   uav.at_depot: At-depot state remains unchanged (though must be False)
                else:  # If UAV still has energy
                    uav.energy -= expected_energy_consumed  # Energy consumed

                    # Calculate distance to the destination
                    dx, dy = dest_x - uav.x, dest_y - uav.y
                    rem_dist = math.hypot(dx, dy)

                    if rem_dist > uav.velocity:  # If UAV doesn't arrive at the destination
                        # Advance towards its destination
                        uav.x += uav.velocity * dx / rem_dist
                        uav.y += uav.velocity * dy / rem_dist

                        #   uav.hooked_request: Hooked request remains unchanged
                        uav.at_depot = False  # Must not at some depot

                    else:  # If UAV arrives at the destination
                        uav.x, uav.y = dest_x, dest_y  # Update coordinate
                        if dest_type == 1:  # If arrives at some depot
                            uav.energy = uav.energy_lim  # Energy replenished
                            # uav.hooked_request: Hooked request remains unchanged
                            uav.at_depot = True  # At some depot
                        elif dest_type == 2:  # If arrives at some pickup point
                            uav.at_depot = False  # At-depot state turns to "False"
                            # If the pickup time window is respected
                            if (self.R_unhooked_dict[req_id]["pk_start"] <=
                                    self.t <= self.R_unhooked_dict[req_id]["pk_ddl"]):
                                # Hook the corresponding request by its id
                                uav.hooked_request = (self.R_unhooked_dict[req_id]["de_x"],
                                                      self.R_unhooked_dict[req_id]["de_y"])
                                hooked_request_id_set.add(req_id)  # Record the hooked request id
                            # If arrives the pickup point too early
                            elif self.t < self.R_unhooked_dict[req_id]["pk_start"]:
                                # uav.hooked_request: Hooked request id remains unchanged (Must be "None")
                                pass
                            else:  # If arrive the pickup point too late
                                ###############
                                #   Impossible to happen by the following self.R_unhooked_dict maintenance
                                pass
                                ###############
                                # uav.hooked_request: Hooked request id remains unchanged (Must be "None")

                        else:  # If arrives at the corresponding delivery point
                            uav.at_depot = False  # At-depot state turns to "False"
                            if self.R_possible_dict[req_id]["de_start"] <= self.t <= self.R_possible_dict[req_id][
                                "de_ddl"]:  # If the delivery time window is respected
                                uav.hooked_request = None  # Hooked request state turns to "None"
                                finished_request_id_set.add(req_id)  # Record the finished request id

                            elif self.t < self.R_possible_dict[req_id][
                                "de_start"]:  # If arrive the delivery point too early
                                # uav.hooked_request: Hooked request id remains unchanged (Must be some integer)
                                pass

                            else:  # If arrive the delivery point too late
                                ###############
                                #   Impossible to happen by the following self.R_possible_dict maintenance
                                pass
                                ###############
                                uav.hooked_request = None  # Turns to the no hooked request state

            # If the UAV runs out of energy in the air, or returns to depots after no more requests
            if (not uav.at_depot and uav.energy <= 0.) or (self.t > self.horizon_R and uav.at_depot):
                uav.is_terminated = True  # Set the termination flag to True

        #   #   Update two request dicts
        # Ids of the requests whose pickup ddl is exceeded
        missed_request_id_set = {k for k, v in self.R_unhooked_dict.items() if v["pk_ddl"] <= self.t}

        #################
        #   Rewards for missed ones?
        pass
        #################

        # Ids of the requests whose delivery ddl is exceeded
        failed_request_id_set = {k for k, v in self.R_possible_dict.items() if v["de_ddl"] <= self.t}

        #################
        #   Rewards for failed ones?
        pass
        #################

        # Remove the missed, failed and finished ones from the possible request dict (impossible in the future)
        tmp2 = missed_request_id_set | failed_request_id_set | finished_request_id_set
        self.R_possible_dict = {k: v for k, v in self.R_possible_dict.items() if k not in tmp2}

        # Remove the missed and hooked ones from the unhooked request dict (no need to consider failed ones explicitly)
        tmp1 = missed_request_id_set | hooked_request_id_set
        self.R_unhooked_dict = {k: v for k, v in self.R_unhooked_dict.items() if k not in tmp1}

        # All - missed - failed = possible
        # All - missed - failed - hooked = unhooked
        # Hooked + unhooked = possible

        #   Generate new requests (possibly)
        self.step_request()

        truncated = self.t > self.T_trunc  # Check if the environment is truncated
        terminated = self.check_terminated  # Check if the environment is terminated

        return reward, self.state, truncated, terminated

    def step_request(self):
        """
        Obtain newly arrived requests and update possible request dict and unhooked request dict accordingly
        """
        if self.rng.random() > 0.5:  # Each time step has 50% probability of generating new requests
            new_generated_request_num = self.rng.integers(1, self.R_density,
                                                          endpoint=True)  # Determine newly generated request number
            # Generate new requests
            new_generated_requests_dict = {i: self.gen_request()
                                           for i in range(self.R_id, self.R_id + new_generated_request_num)}
            self.R_id += new_generated_request_num  # Request id update
            self.R_possible_dict.update(new_generated_requests_dict)  # Add new requests into possible request dict
            self.R_unhooked_dict.update(new_generated_requests_dict)  # Add new requests into unhooked request dict


class Dataset_ENV(DIY_Env):
    """
    Dataset Source: https://github.com/cssartori/pdptw-instances
    """

    def __init__(self, depot_num: int = 5, uav_num: int = 50, uav_type_num: int = 1, seed: int = 7513,
                 instance_path: str = "", cmd_queue: Optional[Queue] = None, data_queue: Optional[Queue] = None, ):
        self.instance_path = instance_path
        self.cmd_queue = cmd_queue
        self.data_queue = data_queue
        self.R_pending_list = None
        self.data_lines = None
        super().__init__(depot_num=depot_num, uav_num=uav_num, uav_type_num=uav_type_num, seed=seed)

    def init_env(self):
        self.process_instance()
        super().init_env()

    def process_instance(self):
        data_lines = dict()
        with open(self.instance_path, "r", encoding="utf-8") as f:  # Convert .txt instance file into the environment
            for _ in range(10):  # Read the general information about the instance
                k, v = f.readline().strip().split(":")
                data_lines[k.strip()] = v.strip()

            if f.readline().strip() != "NODES":  # Process the 11th "NODE" line
                raise ValueError("Illegal instance format")

            data_lines["SIZE"] = int(data_lines["SIZE"])
            data_lines["ROUTE-TIME"] = int(data_lines["ROUTE-TIME"])
            data_lines["NODES"] = dict()

            for _ in range(data_lines["SIZE"]):  # Get the raw information of NODES
                tmp_list = f.readline().strip().split(" ")
                data_lines["NODES"][int(tmp_list[0])] = {
                    "Latitude": float(tmp_list[1]),
                    "Longitude": float(tmp_list[2]),
                    "TW_start": int(tmp_list[4]),
                    "TW_end": int(tmp_list[5]),
                    "pk_pair": int(tmp_list[7]),
                    "de_pair": int(tmp_list[8]),
                }

        # Determine the map geography scope
        minn_lat = min(node["Latitude"] for node in data_lines["NODES"].values())  # Min latitude of all nodes in degree
        maxn_lat = max(node["Latitude"] for node in data_lines["NODES"].values())  # Max latitude of all nodes in degree
        minn_lon = min(
            node["Longitude"] for node in data_lines["NODES"].values())  # Min longitude of all nodes in degree
        maxn_lon = max(
            node["Longitude"] for node in data_lines["NODES"].values())  # Max longitude of all nodes in degree
        print(f"Map geography scope: longitude: {minn_lon}~{maxn_lon} degree, latitude: {minn_lat}~{maxn_lat} degree")
        print(f"Map geography span: longitude: {maxn_lon - minn_lon} degree, latitude: {maxn_lat - minn_lat} degree")

        # Determine the 2D map width and height (padding is not considered here) in meters
        self.W = EARTH_RADIUS * math.cos(math.radians(minn_lat)) * math.radians(maxn_lon - minn_lon)
        self.H = EARTH_RADIUS * math.radians(maxn_lat - minn_lat)
        print(f"Map width: {self.W}, height: {self.H}, ratio (width/height): {self.W / self.H}")

        self.horizon_R = data_lines["ROUTE-TIME"]  # Record the time horizon
        self.T_trunc = self.horizon_R + 100  # Assume that the return takes maximum 100 minutes

        # Infer the coordinates of nodes
        for node in data_lines["NODES"].values():
            node["x"] = EARTH_RADIUS * math.cos(math.radians(minn_lat)) * math.radians(node["Longitude"] - minn_lon)
            node["y"] = EARTH_RADIUS * math.radians(node["Latitude"] - minn_lat)

        # Map background figure obtain
        self.bg_pic_path = get_bg_pic(minn_lon, maxn_lon, minn_lat, maxn_lat, self.cmd_queue, self.data_queue)

        self.data_lines = data_lines

    def k_means_depot(self):
        """
        Generate (self.D_num - 1) depot coordinates using K means clustering
        Returns:
            A list of (D.x, D.y) coordinates
        """
        k = self.D_num - 1  # Random depot number
        if k <= 0:
            return []

        n = int((self.data_lines["SIZE"] - 1) / 2)  # The number of total requests
        points = np.asarray([((self.data_lines["NODES"][i]["x"] + self.data_lines["NODES"][i + n]["x"]) / 2.,
                              (self.data_lines["NODES"][i]["y"] + self.data_lines["NODES"][i + n]["y"]) / 2.)
                             for i in range(1, n + 1)], dtype=float)  # Get the mid-point of request pairs
        # Determine the depot locations using kmeans
        centers, _ = kmeans2(data=points, k=k, iter=100, minit="++", seed=self.rng)

        centers = [(x, y) for x, y in centers]
        return centers

    def init_depot(self):
        """
        Depot initialization
        """
        self.D_list.append(
            (self.data_lines["NODES"][0]["x"], self.data_lines["NODES"][0]["y"]))  # NODE 0 is inherently a depot
        self.D_list += self.k_means_depot()

    def init_request(self):
        """
        Request initialization
        """
        R_all_num = int((self.data_lines["SIZE"] - 1) / 2)  # The number of total requests
        # Store the dynamic requests (index is the arrival time)
        self.R_pending_list = [[] for _ in range(self.data_lines["ROUTE-TIME"])]
        for i in range(R_all_num):  # Raw request format convert
            tmp_dict = {
                "pk_x": self.data_lines["NODES"][i + 1]["x"],
                "pk_y": self.data_lines["NODES"][i + 1]["y"],
                "pk_start": self.data_lines["NODES"][i + 1]["TW_start"],
                "pk_ddl": self.data_lines["NODES"][i + 1]["TW_end"],
                "de_x": self.data_lines["NODES"][i + 1 + R_all_num]["x"],
                "de_y": self.data_lines["NODES"][i + 1 + R_all_num]["y"],
                "de_start": self.data_lines["NODES"][i + 1 + R_all_num]["TW_start"],
                "de_ddl": self.data_lines["NODES"][i + 1 + R_all_num]["TW_end"],
            }
            if tmp_dict["pk_start"] == 0:  # Take the requests with pickup start time = 0 as the initial ones
                self.R_init_dict[self.R_id] = tmp_dict
                self.R_id += 1
            else:
                # Take the remain requests as the dynamic ones with random arrival time
                tmp_index = self.rng.integers(1, tmp_dict["pk_start"], endpoint=True)
                self.R_pending_list[tmp_index].append(tmp_dict)

        self.R_init_num = len(self.R_init_dict)
        self.R_possible_dict = self.R_init_dict
        self.R_unhooked_dict = self.R_init_dict

    def step_request(self):
        new_arrived_requests_dict = {i + self.R_id: r for i, r in
                                     enumerate(self.R_pending_list[self.t])}  # Obtain newly arrived requests
        self.R_id += len(self.R_pending_list[self.t])  # Request id update
        self.R_possible_dict.update(new_arrived_requests_dict)  # Add new requests into possible request dict
        self.R_unhooked_dict.update(new_arrived_requests_dict)  # Add new requests into unhooked request dict


def idiot_take_action(state):
    """
    Idiot policy that all agents stay still forever
    Args:
        state: Environment state

    Returns:
        Action list
    """
    A_list = [(0., 0., 0, 0)] * len(state[2])  # All UAVs stay unmoved
    return A_list


def DPD_Env_process(cmd_queue: Queue, data_queue: Queue):
    """
    Process the user interaction with the environment.
    Args:
        cmd_queue: Communication queue that receives GUI commands
        data_queue: Communication queue that sends feedback to GUI
    """
    env_worker = None
    while True:
        (received, data) = cmd_queue.get()
        if received == "start":
            env_type, env_para = data

            if env_type == 0:
                env_worker = DIY_Env(**env_para)
            elif env_type == 1:
                env_para["cmd_queue"] = cmd_queue
                env_para["data_queue"] = data_queue
                env_worker = Dataset_ENV(**env_para)
                if env_worker.bg_pic_path is None:  # If the background image is not provided
                    continue  # Ignore this command

            s = env_worker.reset()
            data_queue.put(("Initialized", (s, env_worker.W, env_worker.H, env_worker.bg_pic_path, env_worker.horizon_R,
                                            env_worker.T_trunc)))

        elif received == "step":
            if env_worker is not None:
                a = idiot_take_action(env_worker.state)
                r, s, truncated, terminated = env_worker.step(a)
                if terminated:
                    data_queue.put(("Terminated", env_worker.U_are_all_home))
                elif truncated:
                    data_queue.put(("Truncated", env_worker.T_trunc))
                else:
                    data_queue.put(("Stepped", (r, s)))
            else:
                data_queue.put(("Error", "Uninitialized Env Worker"))
        elif received == "end":
            env_worker = None
            data_queue.put(("End", "Environment Ended"))
        elif received == "Quit":
            break


if __name__ == '__main__':
    env = DIY_Env()
    env.reset()
    A_list = [(0., 0., 0, 0)] * env.U_num
    for _ in range(50):
        reward, (t, depot_info, UAV_info, unhooked_request_info), trunc, termin = env.step(A_list)
        print('----------------------------------------------------------------')
        print(f"Time step: ", t)
        print(f"Reward: ", reward)
        print(f"Unhooked Request Number: {len(unhooked_request_info)}")
    pass
