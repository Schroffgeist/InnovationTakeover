import re

def sanitize_filename(filename):
    """
    Removes or replaces characters that can be problematic for shells or file systems.
    """
    # Replace common problematic characters with an underscore
    problematic_chars = '[$&|!*\'"`@~#\\/]'
    sanitized = "".join(["_" if c in problematic_chars else c for c in filename])
    # Replace multiple spaces with a single space
    sanitized = re.sub(r'\s+', ' ', sanitized).strip()
    return sanitized

title = "Troika Triunfal del RIC (Rusia/India/China) en Tianjín: ¿El Gran Error de EU? | Alfredo Jalife"
uploader_id = "@AlfredoJalifeR"
channel_id = "UClfxfOThZDPL_c0Ld7psDsw"
playlist = None

title_clean = sanitize_filename(title)
uploader_id_clean = sanitize_filename(uploader_id.replace('@', ''))
channel_id_clean = sanitize_filename(channel_id)
playlist_clean = sanitize_filename(playlist) if playlist else ""

print(f"title_clean: {title_clean}")
print(f"uploader_id_clean: {uploader_id_clean}")
print(f"channel_id_clean: {channel_id_clean}")
print(f"playlist_clean: {playlist_clean}")
