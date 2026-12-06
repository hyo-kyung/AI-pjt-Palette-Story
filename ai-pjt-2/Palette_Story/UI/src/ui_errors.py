"""Show fixed public guidance; exception details belong in server logs only."""
import logging

MESSAGES = {
    'search': '작품 검색에 실패했습니다. 잠시 후 다시 시도해 주세요.',
    'index': '색인 상태를 확인하지 못했습니다. 실행 설정과 색인 경로를 확인해 주세요.',
    'wiki': '외부 자료를 가져오지 못해 기존 자료로 진행합니다.',
    'review': '감상 가이드를 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.',
    'answer': '답변을 생성하지 못했습니다. 잠시 후 다시 질문해 주세요.',
}

def public_message(operation, error=None):
    if isinstance(error, RuntimeError) and str(error).startswith('GMS_KEY가 없습니다'):
        return 'API 키가 설정되지 않았습니다. src/.env의 GMS_KEY 설정을 확인해 주세요.'
    return MESSAGES.get(operation, '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.')

def log_error(operation, error):
    logging.getLogger(__name__).error('%s operation failed', operation,
        exc_info=(type(error), error, error.__traceback__))

def report_error(operation, error):
    import streamlit as st
    log_error(operation, error)
    st.error(public_message(operation, error))
