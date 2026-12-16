from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F


class ResidualBlock(nn.Module):
    def __init__(self, hidden_size: int):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Linear(hidden_size, hidden_size),
            nn.LayerNorm(hidden_size),
            nn.ReLU(),
            nn.Linear(hidden_size, hidden_size),
            nn.LayerNorm(hidden_size),
        )

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        return F.relu(inputs + self.layers(inputs))


class ValueNet(nn.Module):
    def __init__(self, hidden_size: int = 512, num_blocks: int = 2):
        super().__init__()
        self.input_layer = nn.Sequential(nn.Linear(324, hidden_size), nn.LayerNorm(hidden_size), nn.ReLU())
        self.blocks = nn.Sequential(*(ResidualBlock(hidden_size) for _ in range(num_blocks)))
        self.output_layer = nn.Linear(hidden_size, 1)

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        if inputs.ndim != 2 or inputs.shape[1] not in (54, 324):
            raise ValueError("input must have shape (N, 54) or (N, 324)")
        if inputs.shape[1] == 54:
            inputs = F.one_hot(inputs.long(), num_classes=6).flatten(1)
        inputs = inputs.to(dtype=self.input_layer[0].weight.dtype)
        return self.output_layer(self.blocks(self.input_layer(inputs)))