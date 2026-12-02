"""Synthetic OpenCV/Ultralytics boundaries used by offline unit tests."""


class FakeTensor:
    def __init__(self, values):
        self.values = values

    def int(self):
        return FakeTensor([int(value) for value in self.values])

    def tolist(self):
        return list(self.values)


class FakeBoxes:
    def __init__(self, detections):
        self.xyxy = FakeTensor([row["bbox"] for row in detections])
        self.id = FakeTensor([row["tid"] for row in detections]) if detections else None
        self.cls = FakeTensor([row["cls"] for row in detections])
        self.conf = FakeTensor([row["conf"] for row in detections])


class FakeResult:
    def __init__(self, detections):
        self.boxes = FakeBoxes(detections) if detections else None


class FakeModel:
    UVH_NAMES = {0: "Hatchback", 1: "Sedan", 2: "SUV", 3: "MUV", 4: "Bus", 5: "Truck", 6: "Three-wheeler", 7: "Two-wheeler", 8: "LCV", 9: "Mini-bus", 10: "Tempo-traveller", 11: "Bicycle", 12: "Van", 13: "Others", 42: "Unmapped Exact Label"}

    def __init__(self, names=None):
        self.names = dict(names or self.UVH_NAMES)
        self.calls = []
        self.predictor = object()

    def track(self, frame, **kwargs):
        self.calls.append((frame, kwargs))
        if isinstance(frame, dict) and frame.get("error"):
            raise RuntimeError("synthetic inference failure")
        detections = frame.get("detections", []) if isinstance(frame, dict) else []
        return [FakeResult(detections)]


class FakeCapture:
    def __init__(self, video):
        self.video = video
        self.index = 0
        self.current_pts = 0.0
        self.released = False

    def isOpened(self):
        return self.video.get("opened", True)

    def get(self, prop):
        if prop == FakeCV2.CAP_PROP_FPS:
            return self.video.get("fps", 20.0)
        if prop == FakeCV2.CAP_PROP_POS_MSEC:
            return self.current_pts
        return 0.0

    def read(self):
        frames = self.video.get("frames", [])
        if self.index >= len(frames):
            return False, None
        frame = frames[self.index]
        if frame is False:
            self.index += 1
            return False, None
        self.current_pts = self.index * 1000.0 / self.video.get("fps", 20.0)
        self.index += 1
        return True, frame

    def release(self):
        self.released = True


class FakeCV2:
    CAP_PROP_FPS = 5
    CAP_PROP_POS_MSEC = 0

    def __init__(self, videos):
        self.videos = videos
        self.captures = []

    def VideoCapture(self, path):
        capture = FakeCapture(self.videos[str(path)])
        self.captures.append(capture)
        return capture
