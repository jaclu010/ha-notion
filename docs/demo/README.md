# Demo workspace and screenshots

The screenshots in `docs/images/` come from a real Home Assistant talking to `mock_notion.py`, a small fake of the Notion API with an invented household workspace (people "Alex" and "Sam"). No real Notion data is involved.

1. Install Home Assistant in a virtual environment: `pip install homeassistant home-assistant-frontend`.
2. Start the mock and Home Assistant, onboard and set up the integration:

   ```sh
   python docs/demo/setup_demo.py --hass /path/to/venv/bin/hass --config /tmp/demo-config
   ```

   The script copies the integration into the config folder with the API base set to the mock, adds a dashboard and an example automation, and writes `demo_token.json` with an access token.
3. Optionally make some changes so the event entity has a history (complete an item, change an assignee, add an item), waiting for a refresh (15 s) between them.
4. Take the screenshots with Playwright:

   ```sh
   node docs/demo/screenshots.mjs /tmp/demo-config /tmp/shots [name ...]
   ```

   Set `PLAYWRIGHT_PATH` if Playwright is not installed next to the script.
5. Reduce the PNGs to 256 colours before adding them to `docs/images/` (they should stay well under 300 KB).
