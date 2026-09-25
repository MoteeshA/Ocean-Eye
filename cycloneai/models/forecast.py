"""Small GRU track, environment and satellite fusion models."""
from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F


class TrackEncoder(nn.Module):
    def __init__(self, input_size: int, hidden_size: int = 48):
        super().__init__()
        self.gru = nn.GRU(input_size, hidden_size, batch_first=True)
        self.dropout = nn.Dropout(0.15)

    def forward(self, x):
        _, h = self.gru(x)
        return self.dropout(h[-1])


class EnvironmentEncoder(nn.Module):
    def __init__(self, input_size: int, hidden_size: int = 20):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(4 * input_size, 48), nn.ReLU(), nn.Dropout(0.15),
                                 nn.Linear(48, hidden_size), nn.ReLU())

    def forward(self, x):
        return self.net(x.flatten(1))


class SatelliteEncoder(nn.Module):
    """Shared per-frame CNN. First 3 planes are values, next 3 are masks."""
    def __init__(self, hidden_size: int = 20):
        super().__init__()
        self.cnn = nn.Sequential(
            nn.Conv2d(6, 8, kernel_size=5, stride=4, padding=2), nn.ReLU(),
            nn.Conv2d(8, 12, kernel_size=3, stride=2, padding=1), nn.ReLU(),
            nn.Conv2d(12, 16, kernel_size=3, stride=2, padding=1), nn.ReLU(),
        )
        self.proj = nn.Sequential(nn.Linear(16, hidden_size), nn.ReLU(), nn.Dropout(0.15))
        self.temporal = nn.GRU(hidden_size, hidden_size, batch_first=True)

    def forward(self, x):
        # x: B,T,6,H,W. Missing pixels were filled with normalized zero and
        # remain distinguishable from true values through the mask planes.
        b, t, c, h, w = x.shape
        flat = x.reshape(b * t, c, h, w)
        valid = flat[:, 3:6].amax(dim=1, keepdim=True)
        features = self.cnn(flat)
        valid_small = F.adaptive_avg_pool2d(valid, features.shape[-2:])
        pooled = (features * valid_small).sum(dim=(-2, -1)) / valid_small.sum(dim=(-2, -1)).clamp_min(1.0)
        pooled = self.proj(pooled).reshape(b, t, -1)
        _, hlast = self.temporal(pooled)
        return hlast[-1]


class ForecastModel(nn.Module):
    def __init__(self, variant: str, track_features: int, env_features: int = 0,
                 hidden_size: int = 48, env_hidden: int = 20, sat_hidden: int = 20):
        super().__init__()
        self.variant = variant
        self.track = TrackEncoder(track_features, hidden_size)
        dims = [hidden_size]
        if variant in {"track_env", "full"}:
            self.environment = EnvironmentEncoder(env_features, env_hidden)
            dims.append(env_hidden)
        if variant in {"track_sat", "full"}:
            self.satellite = SatelliteEncoder(sat_hidden)
            dims.append(sat_hidden)
        self.head = nn.Sequential(nn.Linear(sum(dims), 48), nn.ReLU(), nn.Dropout(0.2),
                                  nn.Linear(48, 9))

    def forward(self, track, env=None, satellite=None):
        reps = [self.track(track)]
        if self.variant in {"track_env", "full"}:
            if env is None: raise ValueError("environment features required")
            reps.append(self.environment(env))
        if self.variant in {"track_sat", "full"}:
            if satellite is None: raise ValueError("satellite frames required")
            reps.append(self.satellite(satellite))
        return self.head(torch.cat(reps, dim=1)).reshape(-1, 3, 3)


def count_parameters(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
