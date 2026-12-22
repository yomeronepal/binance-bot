"""Read-only strategy guide endpoint for each running bot."""
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from signals.strategy_guide import build_guide


@api_view(['GET'])
@permission_classes([AllowAny])
def strategy_guide(request, bot):
    """Rules and live config of a bot. GET /api/strategy-guide/<bot>/

    Args:
        request: DRF request.
        bot: Bot slug.

    Returns:
        Guide JSON, or 404 for an unknown bot.
    """
    guide = build_guide(bot)
    if guide is None:
        return Response({'detail': 'Unknown bot'}, status=status.HTTP_404_NOT_FOUND)
    return Response(guide)
