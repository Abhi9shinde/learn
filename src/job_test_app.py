import json

from assistant.api.app import create_app
from assistant.services.job_worker import JobContext


async def seed_processing_handler(
    payload: dict,
    context: JobContext,
) -> None:
    # Resolve the input file through M3's permitted-folder boundary.
    input_path = context.resolve_file_path("data/job_seed.json")

    with input_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    records = data["records"]
    total = len(records)
    processed_records = []

    for index, record in enumerate(records, start=1):
        # Basic validation for each record.
        if record.get("name") and record.get("email"):
            processed_records.append(record)

        progress = int(index / total * 100) if total else 100

        await context.report_progress(
            progress,
            f"Processed {index} of {total} records",
            checkpoint={"last_processed": index},
        )

    # Save the processing result inside the permitted folder.
    output_path = context.resolve_file_path("data/job_seed_processed.json")

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(
            {"records": processed_records},
            file,
            indent=2,
        )


app = create_app(job_handlers={"seed_processing": seed_processing_handler})
