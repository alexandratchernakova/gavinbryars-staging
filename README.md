# gavinbryars.com staging

Static build of gavinbryars.com. `build.py` reads posts and events from the Payload API, renders every page into `_site/`, downloads the media and GitHub Actions publishes it to GitHub Pages.

- `templates/` section and listing pages, `_post.html` and `_event.html` are the post and event layouts
- `assets/` styles, script, fonts, favicons, robots.txt (blocks search engines)
- Staging only: not the live site.
