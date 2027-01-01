# PSP Media Suite
<img src="Icon.png" width="20%">  
A media sync application to convert and load music, music playlists and videos from YT onto a USB connected PSP (1000/2000/3000/Go) or using a USB SD card reader easily.
Syncs quickly, no file conversions or extra steps needed. Supports Linux and Windows.   
<br>
<br>
Telegram Support Group: https://t.me/psp_mediasuite
<br>
<br>

## Version 2 (in development)

The desktop app has a new interface and a new transfer engine, and there is now an Android app.

![Music library](Screenshot/v2-music.png)
![Syncing, in another month's colour](Screenshot/v2-sync.png)

**New in v2**
- A flat, simple look in a soft pastel of the colour the PSP wears each month, or one you pick, with large titles and every button named in plain words. It grows with the window, so text and covers stay comfortable on a large screen.
- Your PSP, its free space and Sync are always in view along the bottom. Music, videos, photos and playlists each have their own page, as a wall of covers or as a list, with filtering and sorting.
- Drop files or whole folders anywhere on the window. Music, videos and photos are recognised and converted for you.
- The queue shows real progress for each item, can be stopped, retries what failed, and is still there after a restart. Several items are prepared at once.
- **Photos**: resized for the PSP screen and copied to `PICTURE`.
- **Backup and restore**: copies only what is missing, never deletes, and can include game saves.
- Videos that are not widescreen keep their shape instead of being stretched, and quality can be set for each video.
- MP3s and videos the PSP can already play are copied as they are, and your own music keeps its artist, album and cover.
- Playlists show songs that are missing, and stay correct when you rename or delete a song.

## Android app (in development)

<p>
  <img src="Screenshot/v2-android-music.png" width="24%" alt="Music on Android">
  <img src="Screenshot/v2-android-connect.png" width="24%" alt="Ways to connect a PSP">
  <img src="Screenshot/v2-android-playlist.png" width="24%" alt="A playlist">
</p>

Works on Android 8 and newer, and reaches your PSP in three ways:
- **USB OTG**: plug the PSP into the phone with an OTG adapter. If Android does not open it by itself, the app can talk to the PSP directly (Memory Sticks over 2 GB).
- **SD card**: put the PSP's microSD card in the phone. Android 11 and newer ask you to allow "All files access" for this.
- **Wi-Fi (FTP)**: run an FTP server on a PSP with custom firmware. The app can search your network for it.

You can share videos and playlists from the YouTube app, or files from any app, straight into the queue. Copying goes on in the background with a notification. Playlists, covers, photos, backup and the demo PSP work as on the desktop. The wireless page for the PSP browser is only in the desktop app.

To build it, install Android Studio (or the Android SDK and Java 17 or newer) and run `./gradlew :app:assembleDebug` in the `android` folder. The APKs appear in `android/app/build/outputs/apk/debug`. `./gradlew :app:testDebugUnitTest` runs the tests and needs FFmpeg on the computer.

# Earlier versions

**PSP Media Suite 1.8.3**
<img width="1920" height="1080" alt="Screenshot 2026-10-17 12 44 02 PM" src="https://github.com/user-attachments/assets/1da776a8-8b67-4b6f-b8a3-83a81431f257" />


PSP-Media Suite v1.7
![psp mp3 video youtube loader](Screenshot/Screenshot-1-7-main-homepage-psp-media-suite.png)

========================================

v1.7 adds a new wireless webpage download server, you can use PSP browser to download music and videos onto the Memorystick or internal storage (incase of PSPGo) without needing a USB cable!
![psp mp3 video youtube loader](Screenshot/Screenshot1-7-psp-video-music-mp3-download-directly.png)
<p align="left">
  <img src="Screenshot/ezgif-69db481c146a68a6.gif" width="400" alt="download videos mp3 music on psp directly without pc">
</p>

========================================

1.7 onwards you can forward browser cookies to psp-ms to prevent being ratelimited by ytdlp
1.6 onwards dark mode is available, easily switch between the two with 1.7 onwards
![psp mp3 video youtube loader](Screenshot/Screenshot-1-7-dark-light-modes-and-info-page.png)

========================================

v1.6 PSP-MS onwards added creating a new , and managing items inside a, playlist on your PSP
![psp mp3 video youtube loader](Screenshot/Screenshot1-7-psp-playlist-management.png)

**Features**
1. Add Music, Music Playlists and Videos to the PSP, with thumbnails for music, music playlists and videos.
2. Handles mix of Music and Videos to be synced, you can just select a bunch of music and videos together, hit send and grab a cup of tea, let it do its thing
3. Supports manually adding already downloaded music and video files from local storage 
4. Needs no conversions, mp3 and mp4 files are formatted for PSP
5. Supports Music Album art and Video thm files for thumbnails
6. Music will show up on XMB's Music section
7. Playlists will show up in XMB -> Music -> Playlist section
8. Videos would show up in XMB's Video section
9. Addded progress log in v1.4 which is now live. v1.4 also brings a slight ui redesign with 2 column view better suited for landscape devices.
10. v1.5 brings a cleaner ui experience and improvements both functional and aesthetic
11. v1.6 bring management of playlists, music and video files that are already stored on the psp along with a UI redesign
12. v1.7 brings web download feature. you can directly download mp3 and videos onto the psp's storage with a local web server running on the psp ms app on your pc
13. v1.8 / v1.8.1 introduces modular core & UI architecture, video playlist synchronization, PSP Go dual-storage detection (Internal 16GB + M2 slot), custom storage folder picker, frosted header wave aesthetics, and macOS build support.
14. v1.8.3 fixes the HTTP 403 errors when downloading from YouTube.

**HOW TO USE?**
- Open the PSP-MS (exe for windows, app package on Linux)
- Connect PSP using a USB Data cable and open "USB Connection" in PSP settings (left most section)
- Hit refresh on PSP-MS (top right), the device connection should show up with the remaining storage on the memory card via psp's usb connection or a usb sd card reader (or internal storage in case of PSP go).
- Now select Music or Playlist or Video, search your stuff and add to the queue. You can switch between Video and Music tabs while adding stuff to the queue, itll automatically sort them into mp3 and mp4. Playlist support was added in v1.5 and they download as a single queue item
- Hit Send Queue to PSP, and let it do its thing, Music doesnt take long, Videos take less than 1/4th of the actual video duration (so a 4min long Music video would be downloaded, converted and sent within a minute)
- Done, unplug your psp and enjoy the stuff you downloaded in the Music and Video sections of the XMB
(NOTE)- Use this tool responsibly and do not download media that you dont own a license for.

# VIDEO DEMO (v1.3) ↓
<p align="left">
  <a href="https://www.youtube.com/watch?v=JdQSQSG4Vfc" target="_blank">
    <img src="https://img.youtube.com/vi/JdQSQSG4Vfc/maxresdefault.jpg" alt="Watch the video" width="640" height="360" border="10" />
  </a>
</p>
(video shows v1.3 only, latest v1.4 and above brings new changes which you can learn about in the releases page)

# Run v2 from source on Linux or a Chromebook
Open a terminal and run:

```bash
git clone -b v2 https://github.com/vmg265/PSP-Media-Suite.git ~/PSP-Media-Suite-v2
bash ~/PSP-Media-Suite-v2/install-from-source.sh
```

It adds "PSP Media Suite 2" to the app menu and leaves an installed release alone. To update, run `git pull` in that folder and the installer again.

# Build from source Instructions -
WINDOWS:
1. Open CMD and download the source:
git clone https://github.com/vmg265/PSP-Media-Suite.git
cd PSP-Media-Suite
2. Download FFmpeg for Windows here: https://www.gyan.dev/ffmpeg/builds/. Extract both ffmpeg.exe and ffprobe.exe and place them in the root of your project folder (PSP-Media-Suite).
3. Install dependencies (Ensure Python 3.10+ is installed):
pip install pyinstaller -r requirements.txt
   Then copy the bundled Deno runtime (needed for YouTube downloads) into the project folder:
python -c "import deno, shutil; shutil.copy(deno.find_deno_bin(), '.')"
4. Compile the executable:
python -m PyInstaller --onefile --windowed --icon=icon.ico --name "PSP-Media-Suite-Win" --add-binary "ffmpeg.exe;." --add-binary "ffprobe.exe;." --add-binary "deno.exe;." --add-data "Icon.png;." --add-data "assets;assets" app.py
5. After the compilation is done, your .exe will be available in the dist/ folder!

LINUX:
1. Clone the repo:
git clone https://github.com/vmg265/PSP-Media-Suite.git
cd PSP-Media-Suite
2. Install FFmpeg and copy both binaries into your project folder:
sudo apt install ffmpeg
cp $(which ffmpeg) .
cp $(which ffprobe) .
3. Install dependencies:
pip3 install pyinstaller -r requirements.txt
   Then copy the bundled Deno runtime (needed for YouTube downloads) into the project folder:
python3 -c "import deno, shutil; shutil.copy(deno.find_deno_bin(), '.')"
4. Compile the executable:
python3 -m PyInstaller --onefile --windowed --name "app" --add-binary "ffmpeg:." --add-binary "ffprobe:." --add-binary "deno:." --add-data "Icon.png:." --add-data "assets:assets" app.py
5. After compilation, the app will be available in the dist/ folder. To make it available to your desktop, run:
cp dist/app . 
bash install.sh


RUN AND TEST WITHOUT COMPILING:
With FFmpeg installed, `pip install -r requirements.txt pytest`, then `python app.py` starts the app and `python -m pytest tests` runs the tests. The tests use a pretend memory card, so no PSP is needed.

DEMO MODE:
Click the version number in Settings seven times to turn on developer mode. It adds a page with a pretend PSP (or a PSP Go with both storages) full of sample media, sample files for the queue, and buttons to pull the cable during a sync or make the card nearly full. The demo PSP is a real folder on your computer, so everything you do with it really happens.

The code is split in two: `core/` does the work and knows nothing about the interface, and `ui/` is the PySide6 (Qt) interface.

# To-do
- add sd card mount support (done in 1.4p)
- add music playlist capabilities (done in v1.5p)
- add a manual upload feature to send already downloaded mp3/mp4s (done in 1.5p)
- add a local view to see what videos and music is already on the storage device (done in 1.6p)
- Video Playlists implementation (done)
- Music library backup and restore, also between PSPs (done in v2)
- Search bar, thumbnails and grid view in media management (done in v2)
- More adaptable layout (done in v2)
- Thumbnail upload for existing music and videos (done in v1.8)
- Resize options for each video in the queue (done in v2)
- Photos upload (done in v2)
- Android app with USB OTG, SD card and Wi-Fi FTP support (in development)

# Licence
PSP Media Suite is free software under the [GNU General Public License v3.0](LICENSE). You may use, share and change it, as long as versions you share stay under the same licence and come with their source code.

It includes or uses other projects under their own licences, among them FFmpeg, yt-dlp, Deno, PySide6 (Qt) and mutagen on the desktop, and youtubedl-android, libaums and Apache Commons Net on Android. The icons are from Lucide (ISC). The fonts Figtree, Barlow Condensed and M PLUS 1 are under the SIL Open Font License; their licence texts are in `assets/fonts`.
