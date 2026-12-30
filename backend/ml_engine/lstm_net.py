"""PyTorch LSTM sequential model for dual-head market direction & return forecasting."""

import torch
import torch.nn as nn


class MarketLSTM(nn.Module):
    def __init__(self, input_size: int, hidden_size: int = 48, num_layers: int = 2, dropout: float = 0.25) -> None:
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.norm = nn.LayerNorm(hidden_size)
        self.classifier = nn.Sequential(
            nn.Linear(hidden_size, 24),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(24, 3),  # DOWN, SIDEWAYS, UP logits
        )
        self.regressor = nn.Sequential(
            nn.Linear(hidden_size, 16),
            nn.GELU(),
            nn.Linear(16, 1),  # expected future return %
        )

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        out, _ = self.lstm(x)
        last = self.norm(out[:, -1, :])
        logits = self.classifier(last)
        pred_ret = self.regressor(last).squeeze(-1)
        return logits, pred_ret
