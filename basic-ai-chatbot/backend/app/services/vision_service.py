from app.services.ai_client import request_chat_completion

IMAGE_EXTRACTION_SYSTEM_PROMPT = (
    "You extract information from images for a document search system. "
    "Transcribe all visible text exactly, including names, numbers, dates, IDs, "
    "tables, and labels. Then describe the key visual information. "
    "Return plain text only. Do not answer questions."
)


def extract_image_information(image: dict[str, str]) -> str:
    messages = [
        {"role": "system", "content": IMAGE_EXTRACTION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Extract all information from this image."},
                {"type": "image_url", "image_url": {"url": image["data_url"]}},
            ],
        },
    ]
    return request_chat_completion(messages)
