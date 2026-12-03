from celery import shared_task


@shared_task(name="ai_assistant.run_message", ignore_result=True)
def run_message_task(message_pk: int) -> None:
    from .assistant import run_message

    run_message(message_pk)


@shared_task(name="ai_assistant.run_eval", ignore_result=True)
def run_eval_task(run_pk: int) -> None:
    from .evaluation import run_eval

    run_eval(run_pk)
