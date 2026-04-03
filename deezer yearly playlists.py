# This script moves your Favourite Tracks to yearly playlists.
# It creates a new playlist for each year, adds the tracks from that year to it, and optionally removes the tracks from your favourites.
# First, set your ARL in the .env file. Then you can customise the other configuration variables at the top of this script if you want to.

import os

import requests
import urllib.parse
from datetime import datetime

# Configuration variables
# *** Static (you probably don't need to change these)
BASE_URL = "https://www.deezer.com/ajax/gw-light.php"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:148.0) Gecko/20100101 Firefox/148.0"

# *** Authentication (you must configure this for the script to work)
ARL_STRING = str(os.environ.get("DEEZER_ARL"))

# *** Customisation (change these to your liking)
PLAYLIST_NAME_TEMPLATE = "Favourite Tracks from {year}"
REMOVE_TRACKS_FROM_FAVOURITES = False # Set to True if you want to remove tracks from favourites after adding them to playlists.
CLEARANCE_DATE = datetime(2026, 1, 8) # Date on which I migrated my Spotify library to Deezer. That was a mistake.

# *** Logging (useful for debugging, or undoing changes if something goes wrong)
LOG_FAVOURITE_TRACKS = True # Set to True if you want to log tracks that were removed from favourites to a file named "removed_favourites.txt". Useful for debugging and adding them back to favourites later if something goes wrong.
LOG_PLAYLIST_IDS = True # Set to True if you want to log the created playlist IDs to a file named "created_playlists.txt". Useful for debugging and deleting the playlists later if something goes wrong.

################################################################
def deezer_init_session():
    """Initialize session with ARL cookie for authentication."""
    header = {
        'Pragma': 'no-cache',
        'Origin': 'https://www.deezer.com',
        'Accept-Encoding': 'gzip, deflate, br, zstd',
        'Accept-Language': 'en-US,en;q=0.9',
        'User-Agent': USER_AGENT,
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        'Accept': '*/*',
        'Cache-Control': 'no-cache',
        'X-Requested-With': 'XMLHttpRequest',
        'Connection': 'keep-alive',
        'Referer': 'https://www.deezer.com/login',
        'DNT': '1',
    }

    global session

    session = requests.sessions.Session()
    session.headers.update(header)
    session.cookies.update({
        'arl': ARL_STRING,
        'comeback': '1'
    })

def deezer_api_post(method, token="", data=None):
    """Call Deezer's internal API with POST. Most requests use POST."""
    # token is a CSRF token required by some requests, but it doesn't hurt to include it in all.
    params = {
        "method": method,
        "input": "3",
        "api_version": "1.0",
        "api_token": urllib.parse.quote(token),
        "cid": "1992290460"
    }

    res = session.post(BASE_URL, params=params, json=data)
    
    if res.json()['error']:
        print(f"Error calling {method}: {res.json()['error']}")
        return None

    return res.json()['results']

def get_check_form():
    """Retrieve CSRF token."""
    url_get_csrf_token = "https://www.deezer.com/ajax/gw-light.php?method=deezer.getUserData&input=3&api_version=1.0&api_token="
    req = session.post(url_get_csrf_token)
    return req.json()['results']['checkForm']

def get_favourite_tracks(token):
    """Get the authenticated user's favourite tracks."""
    data = deezer_api_post("song.getFavoriteIds", token=token, data={
        "start": 0,
        "nb": 10000
    })
    
    if not data:
        return None

    return data['data']

def get_playlists(token):
    """Get the authenticated user's playlists."""
    data = deezer_api_post("deezer.pageProfile", token=token, data={
        "nb": 10000,
        "tab": "playlists",
        "user_id": "me"
    })
    
    if not data:
        return None

    return data['results']['tab']['playlists']['data']

def create_playlist(name, token):
    """Create a new playlist with the given name."""
    # Creating a playlist on the website sends a GraphQL mutation to https://pipe.deezer.com/api, but it can also be done with a POST request to the same endpoint as other API calls.
    data = deezer_api_post("playlist.create", token=token, data={
        "title": name,
        "description": "Created by a robot.",
        "public": False
    })
    
    if not data:
        return None

    if LOG_PLAYLIST_IDS:
        with open("created_playlists.txt", "a") as f:
            f.write(f"{name}: {data}\n")

    # Return playlist ID as string
    return str(data)

def add_tracks_to_playlist(playlist_id, track_ids, token):
    """Add tracks to a playlist."""
    res = deezer_api_post("playlist.addSongs", token=token, data={
        "playlist_id": playlist_id,
        "songs": [[track_id, 0] for track_id in track_ids],
        "offset": -1
    })
    
    if not res:
        return None
    return True
    
def remove_tracks_from_favourites(track_ids, token):
    """Remove tracks from favourites."""
    res = deezer_api_post("song.removeFavorites", token=token, data={
        "IDS": track_ids
    })
    
    if LOG_FAVOURITE_TRACKS:
        for track_id in track_ids:
            with open("removed_favourites.txt", "a") as f:
                f.write(f"{track_id}\n")
    
    if not res:
        return None
    return True

def main():
    current_year = datetime.now().year

    deezer_init_session()
    token = get_check_form()
    if not token:
        print("Failed to authenticate with Deezer. Please check your ARL.")
        exit(2)

    favourite_tracks = get_favourite_tracks(token)
    if not favourite_tracks:
        print("No favourite tracks returned from server.")
        exit(1)
    
    user_playlists = get_playlists(token)
    if not user_playlists:
        print("Failed to retrieve user playlists. To avoid duplicating playlists, I'll now exit.")
        exit(1)

    tracks_by_year = {}
    tracks_added_on_clearance_date = []

    for track in favourite_tracks:
        date_added = datetime.fromtimestamp(track['DATE_FAVORITE'])
        
        # If the track was added on the clearance date, add it to a separate list and handle it later.        
        if date_added.date() == CLEARANCE_DATE.date():
            tracks_added_on_clearance_date.append(track['SNG_ID'])
            favourite_tracks.remove(track)

        if date_added.year not in tracks_by_year:
            tracks_by_year[date_added.year] = []
        tracks_by_year[date_added.year].append(track['SNG_ID'])

    # Sort the years in ascending order so that older playlists are created first.
    tracks_by_year = dict(sorted(tracks_by_year.items()))

    for year, track_list in tracks_by_year.items():
        playlist_name = PLAYLIST_NAME_TEMPLATE.format(year=year)

        # If the year is the current year, skip and move onto the next year.
        if year >= current_year:
            print(f"Skipping {year} since it's the current year.")
            continue

        # If the playlist already exists, skip and move onto the next year.
        if playlist_name in [playlist['title'] for playlist in user_playlists]:
            print(f"Playlist '{playlist_name}' already exists. Skipping...")
            continue
        
        # If the playlist doesn't exist, and the year isn't the current year, create a playlist and add tracks to it.
        playlist_id = create_playlist(playlist_name, token)
        if not playlist_id:
            print(f"Failed to create playlist for {year}. Skipping {len(track_list)} tracks...")
            continue

        print(f"Created playlist '{playlist_name}' ({playlist_id}). Adding {len(track_list)} tracks...")

        add_tracks_to_playlist(playlist_id, track_list, token)

        if REMOVE_TRACKS_FROM_FAVOURITES:
            remove_tracks_from_favourites(track_list, token)

    # Handle tracks added on the clearance date.
    # Split the array if there are more than 5000 tracks, since Deezer has a limit of 5000 songs per playlist.
    # This will never happen twice (the Favourite Tracks limit is 10000), so no loop is required.
    if len(tracks_added_on_clearance_date) > 5000:
        playlist_id_p1 = create_playlist("Migrated from Spotify (part 1)", token)
        tracks_added_on_clearance_date_p1 = tracks_added_on_clearance_date[:4999]
        print(f"Created playlist 'Migrated from Spotify (part 1)' ({playlist_id_p1}). Adding {len(tracks_added_on_clearance_date_p1)} tracks...")
    
        for track in tracks_added_on_clearance_date_p1:
            add_tracks_to_playlist(playlist_id_p1, tracks_added_on_clearance_date_p1, token)
        
        playlist_id_p2 = create_playlist("Migrated from Spotify (part 2)", token)
        tracks_added_on_clearance_date_p2 = tracks_added_on_clearance_date[5000:]
        print(f"Created playlist 'Migrated from Spotify (part 2)' ({playlist_id_p2}). Adding {len(tracks_added_on_clearance_date_p2)} tracks...") 
        
        for track in tracks_added_on_clearance_date_p2:
            add_tracks_to_playlist(playlist_id_p2, tracks_added_on_clearance_date_p2, token)       
    else:
        playlist_id = create_playlist("Migrated from Spotify", token)

        print(f"Created playlist 'Migrated from Spotify' ({playlist_id}). Adding {len(tracks_added_on_clearance_date)} tracks...")
        
        for track in tracks_added_on_clearance_date:
            add_tracks_to_playlist(playlist_id, tracks_added_on_clearance_date, token)   
    
    # Remove clearance date tracks from favourites if the option is enabled.
    if REMOVE_TRACKS_FROM_FAVOURITES:
        remove_tracks_from_favourites(tracks_added_on_clearance_date, token)

if __name__ == "__main__":
    if not ARL_STRING:
        print("DEEZER_ARL environment variable not set. Copy template.env to .env and set DEEZER_ARL to your ARL cookie value.")
    if ARL_STRING == "replaceme":
        print("Configure your DEEZER_ARL environment variable by copying template.env to .env and setting the value.")
    main()