"""Creator commands: post, post-video, my-notes, delete."""

import os
import re

import click

from ..command_normalizers import select_topic_payload
from ..formatter import (
    extract_note_id,
    maybe_print_structured,
    print_info,
    print_success,
    render_creator_notes,
)
from ..note_refs import save_index_from_notes
from ._common import exit_for_error, handle_command, run_client_action, structured_output_options


def extract_hashtags(body: str) -> list[str]:
    """Extract hashtag names from body text.

    Matches '#tag' at start-of-string or preceded by whitespace.
    Does not match URL fragments like 'https://example.com#section'.
    """
    return re.findall(r"(?:^|(?<=\s))#([^\s#]+)", body)


@click.command()
@click.option("--title", required=True, help="Note title")
@click.option("--body", required=True, help="Note body text")
@click.option("--images", required=True, multiple=True, help="Image file path(s)")
@click.option("--topic", "topics_flag", multiple=True, help="Topic(s)/hashtag(s) to search and attach")
@click.option("--private", "is_private", is_flag=True, help="Publish as private note")
@structured_output_options
@click.pass_context
def post(
    ctx,
    title: str,
    body: str,
    images: tuple[str, ...],
    topics_flag: tuple[str, ...],
    is_private: bool,
    as_json: bool,
    as_yaml: bool,
):
    """Publish an image note."""
    def _publish(client):
        file_ids = []
        for img_path in images:
            print_info(f"Uploading {img_path}...")
            permit = client.get_upload_permit()
            client.upload_file(
                permit["fileId"],
                permit["token"],
                img_path,
                upload_addr=permit.get("uploadAddr"),
            )
            file_ids.append(permit["fileId"])
            print_success(f"Uploaded: {img_path}")

        # Combine CLI --topic flags with hashtags found in the body text
        body_hashtags = extract_hashtags(body)
        all_topics = list(topics_flag) + body_hashtags
        unique_topics = list(dict.fromkeys(all_topics))  # deduplicate, preserve order

        if len(unique_topics) > 10:
            print_info(f"Found {len(unique_topics)} topics, using first 10")
            unique_topics = unique_topics[:10]

        resolved_topics = []
        for t in unique_topics:
            topic_data = client.search_topics(t)
            resolved_topics.extend(select_topic_payload(topic_data, t))

        return client.create_image_note(
            title=title,
            desc=body,
            image_file_ids=file_ids,
            topics=resolved_topics,
            is_private=is_private,
        )

    handle_command(
        ctx,
        action=_publish,
        render=lambda _data: print_success(f"Note published: {title}" + (" (private)" if is_private else "")),
        as_json=as_json,
        as_yaml=as_yaml,
    )


SUPPORTED_VIDEO_EXTS = {".mp4", ".mov"}


@click.command("post-video")
@click.option("--title", required=True, help="Video note title")
@click.option("--body", required=True, help="Video note body text")
@click.option("--video", required=True, help="Video file path (.mp4 / .mov)")
@click.option("--cover", default=None, help="Cover image file path (optional)")
@click.option("--topic", "topics_flag", multiple=True, help="Topic(s)/hashtag(s) to search and attach")
@click.option("--private", "is_private", is_flag=True, help="Publish as private note")
@structured_output_options
@click.pass_context
def post_video(
    ctx,
    title: str,
    body: str,
    video: str,
    cover: str | None,
    topics_flag: tuple[str, ...],
    is_private: bool,
    as_json: bool,
    as_yaml: bool,
):
    """Publish a video note."""
    if not os.path.exists(video):
        raise click.BadParameter(f"Video file not found: {video}", param_hint="--video")
    ext = os.path.splitext(video)[1].lower()
    if ext not in SUPPORTED_VIDEO_EXTS:
        raise click.BadParameter(
            f"Unsupported video format {ext!r}. Supported: {', '.join(sorted(SUPPORTED_VIDEO_EXTS))}",
            param_hint="--video",
        )
    if cover and not os.path.exists(cover):
        raise click.BadParameter(f"Cover image not found: {cover}", param_hint="--cover")

    def _publish(client):
        print_info(f"Uploading video {video}...")
        video_permit = client.get_video_upload_permit()
        client.upload_video(
            video_permit["fileId"],
            video_permit["token"],
            video,
            upload_addr=video_permit.get("uploadAddr"),
        )
        print_success(f"Uploaded video: {video}")

        cover_file_id = None
        if cover:
            print_info(f"Uploading cover {cover}...")
            cover_permit = client.get_upload_permit()
            client.upload_file(
                cover_permit["fileId"],
                cover_permit["token"],
                cover,
                upload_addr=cover_permit.get("uploadAddr"),
            )
            cover_file_id = cover_permit["fileId"]
            print_success(f"Uploaded cover: {cover}")

        body_hashtags = extract_hashtags(body)
        all_topics = list(topics_flag) + body_hashtags
        unique_topics = list(dict.fromkeys(all_topics))
        if len(unique_topics) > 10:
            print_info(f"Found {len(unique_topics)} topics, using first 10")
            unique_topics = unique_topics[:10]

        resolved_topics = []
        for t in unique_topics:
            topic_data = client.search_topics(t)
            resolved_topics.extend(select_topic_payload(topic_data, t))

        return client.create_video_note(
            title=title,
            desc=body,
            video_file_id=video_permit["fileId"],
            cover_file_id=cover_file_id,
            topics=resolved_topics,
            is_private=is_private,
        )

    handle_command(
        ctx,
        action=_publish,
        render=lambda _data: print_success(
            f"Video note published: {title}" + (" (private)" if is_private else "")
        ),
        as_json=as_json,
        as_yaml=as_yaml,
    )


@click.command("my-notes")
@click.option("--page", default=0, help="Page number (0-indexed)")
@structured_output_options
@click.pass_context
def my_notes(ctx, page: int, as_json: bool, as_yaml: bool):
    """List your own published notes."""
    def _my_notes_action(client):
        data = client.get_creator_note_list(page=page)
        notes = data.get("notes", data.get("note_list", []))
        save_index_from_notes(notes)
        return data

    handle_command(
        ctx,
        action=_my_notes_action,
        render=render_creator_notes,
        as_json=as_json,
        as_yaml=as_yaml,
    )


@click.command("delete")
@click.argument("id_or_url")
@structured_output_options
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation")
@click.pass_context
def delete(ctx, id_or_url: str, as_json: bool, as_yaml: bool, yes: bool):
    """Delete a note. Experimental: the public web endpoint is unstable."""
    note_id = extract_note_id(id_or_url)

    if not yes:
        click.confirm(f"Delete note {note_id}?", abort=True)

    try:
        data = run_client_action(ctx, lambda client: client.delete_note(note_id))
        if not maybe_print_structured(data, as_json=as_json, as_yaml=as_yaml):
            print_success(f"Deleted note {note_id}")
    except Exception as exc:
        exit_for_error(exc, as_json=as_json, as_yaml=as_yaml)
