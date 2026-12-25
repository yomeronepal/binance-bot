"""Trade-journal API: why a bot signal fired, its plan and chart.

GET  /api/journal/<bot>/<kind>/<id>/        journal document
GET  /api/journal/<bot>/<kind>/<id>/chart/  candles and indicators
     (?tf=5m|15m|1h|4h|1d picks the candle timeframe)
GET  /api/journal/<bot>/<kind>/<id>/note/   the caller's note
PUT  /api/journal/<bot>/<kind>/<id>/note/   save the caller's note
"""
import logging

import requests
from rest_framework import status as http_status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from signals.journal.common import JournalNotFound
from signals.journal.registry import adapter_for
from signals.models.journal import TradeJournalNote

logger = logging.getLogger(__name__)
MAX_NOTE = 10000


def _run(bot, kind, pk, builder, **options):
    """Call an adapter builder and map failures to HTTP errors.

    Args:
        bot: Bot key.
        kind: 'signal' or 'trade'.
        pk: Primary key.
        builder: Adapter attribute name ('document' or 'chart').
        **options: Extra keyword arguments for the builder.

    Returns:
        DRF Response.
    """
    adapter = adapter_for(bot, kind)
    if adapter is None:
        return Response({'detail': 'Unknown bot or kind.'}, status=http_status.HTTP_404_NOT_FOUND)
    try:
        return Response(getattr(adapter, builder)(kind, pk, **options))
    except JournalNotFound:
        return Response({'detail': 'Not found.'}, status=http_status.HTTP_404_NOT_FOUND)
    except requests.RequestException as exc:
        logger.warning('Journal %s %s/%s/%s market data failed: %s', builder, bot, kind, pk, exc)
        return Response({'detail': 'Market data is unavailable right now.'}, status=http_status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(['GET'])
@permission_classes([AllowAny])
def journal_document(request, bot, kind, pk):
    """Reasons, plan, live position and timeline of a signal or trade."""
    return _run(bot, kind, pk, 'document')


@api_view(['GET'])
@permission_classes([AllowAny])
def journal_chart(request, bot, kind, pk):
    """Candles with the bot's indicators, levels and markers.

    Args:
        request: DRF request; optional ``tf`` query parameter.
        bot: Bot key.
        kind: 'signal' or 'trade'.
        pk: Primary key.

    Returns:
        DRF Response; 400 for a timeframe the bot cannot chart.
    """
    tf = request.query_params.get('tf') or None
    adapter = adapter_for(bot, kind)
    if tf and adapter is not None and tf not in adapter.TIMEFRAMES:
        return Response({'detail': f'Unsupported timeframe {tf}.'}, status=http_status.HTTP_400_BAD_REQUEST)
    return _run(bot, kind, pk, 'chart', tf=tf)


def _note_payload(note):
    """Serialized note.

    Args:
        note: TradeJournalNote or None.

    Returns:
        Dict with text, tags and updated_at.
    """
    if note is None:
        return {'text': '', 'tags': [], 'updated_at': None, 'tag_choices': TradeJournalNote.TAG_CHOICES}
    return {'text': note.text, 'tags': note.tags, 'updated_at': note.updated_at,
            'tag_choices': TradeJournalNote.TAG_CHOICES}


def _clean_tags(tags):
    """Keep known tags only, in order, without duplicates.

    Args:
        tags: Submitted value.

    Returns:
        List of tags.
    """
    if not isinstance(tags, list):
        return []
    return [t for i, t in enumerate(tags) if t in TradeJournalNote.TAG_CHOICES and t not in tags[:i]]


@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def journal_note(request, bot, kind, pk):
    """Read or save the caller's note on a signal or trade."""
    if adapter_for(bot, kind) is None:
        return Response({'detail': 'Unknown bot or kind.'}, status=http_status.HTTP_404_NOT_FOUND)
    lookup = {'user': request.user, 'bot': bot, 'kind': kind, 'object_id': pk}
    if request.method == 'GET':
        return Response(_note_payload(TradeJournalNote.objects.filter(**lookup).first()))
    text = str(request.data.get('text', ''))[:MAX_NOTE]
    note, _created = TradeJournalNote.objects.update_or_create(
        defaults={'text': text, 'tags': _clean_tags(request.data.get('tags', []))}, **lookup)
    return Response(_note_payload(note))
