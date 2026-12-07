"""Адаптеры моделей: единственное место, знающее про провайдера."""

from __future__ import annotations

from laragent.gateways.openai_http import GatewayError as GatewayError
from laragent.gateways.openai_http import ModelNotAllowedError as ModelNotAllowedError
from laragent.gateways.openai_http import OpenAIHTTPGateway as OpenAIHTTPGateway

__all__ = ["GatewayError", "ModelNotAllowedError", "OpenAIHTTPGateway"]
