"""
Legal pages — Privacy Policy and Terms of Service.
Served at /privacy and /terms (public, no auth required).
"""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["legal"])

_BASE_STYLE = """
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
         max-width: 760px; margin: 48px auto; padding: 0 24px;
         color: #24292f; line-height: 1.7; }
  h1 { font-size: 28px; border-bottom: 1px solid #d0d7de; padding-bottom: 12px; }
  h2 { font-size: 18px; margin-top: 32px; }
  p, li { font-size: 15px; color: #444; }
  a { color: #0969da; }
  footer { margin-top: 48px; font-size: 12px; color: #888; border-top: 1px solid #eee; padding-top: 16px; }
"""


@router.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
async def privacy_policy():
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Privacy Policy — ThetaFlow</title>
  <style>{_BASE_STYLE}
    .highlight {{ background:#f6f8fa; border-left:4px solid #0969da; padding:12px 16px;
                  border-radius:0 6px 6px 0; margin:16px 0; }}
  </style>
</head>
<body>
  <h1>Privacy Policy</h1>
  <p><strong>Effective date: May 21, 2026 &nbsp;|&nbsp; Last updated: September 2026</strong></p>

  <p>ThetaFlow ("we", "our", "the application") is a private automated brokerage account
  management application operated by Chatchai Satienpattanakul. The application connects to a
  Charles Schwab brokerage account via API and delivers browser push notifications when account
  activity occurs. This Privacy Policy explains how personal information is collected, used,
  and protected.</p>

  <h2>1. Information We Collect</h2>
  <ul>
    <li><strong>Brokerage account data</strong> — fetched from the Charles Schwab API on behalf
        of the account owner. Stored locally in the application database on a private server.</li>
    <li><strong>Push notification tokens</strong> — stored locally to deliver browser push
        notifications to the owner's registered devices.</li>
    <li><strong>Application settings</strong> — trading rules, watchlists, and preferences
        stored in the local database.</li>
  </ul>

  <h2>2. How We Use Your Information</h2>
  <ul>
    <li>To display portfolio performance and position data in the private dashboard.</li>
    <li>To operate automated account management rules on behalf of the account owner.</li>
    <li>To deliver browser push notifications about account activity and monitor events.</li>
  </ul>

  <h2>3. Data Sharing and Disclosure</h2>
  <div class="highlight">
    <strong>No personal data is shared with third parties for marketing or promotional purposes.</strong>
  </div>
  <p>The only external services that receive any data are:</p>
  <ul>
    <li><strong>AI providers (xAI, Anthropic, and/or OpenAI)</strong> — receive anonymised
        conversation text for AI agent responses. No personally identifiable information or
        financial account numbers are sent.</li>
    <li><strong>Charles Schwab &amp; Co.</strong> — brokerage API used to read account data and
        place orders on behalf of the account owner only.</li>
  </ul>
  <p>No data is sold, rented, or shared with any other third parties for any purpose.</p>

  <h2>4. Data Storage and Security</h2>
  <p>All personal and financial data is stored in a private, password-protected database on a
  dedicated server controlled solely by the application owner. The server is hosted on Google
  Cloud Platform and protected by HTTPS (TLS 1.2+). No data is stored on third-party databases
  or cloud storage services.</p>

  <h2>5. Data Retention</h2>
  <p>Data is retained as long as the application is actively used. The application owner may
  delete all stored data at any time.</p>

  <h2>6. Your Rights and Choices</h2>
  <p>As the sole user of this application, you have full control over all stored data, including
  the right to access, correct, or delete it. You may disable push notifications in your browser
  or remove push subscriptions from the application settings.</p>

  <h2>7. Changes to This Policy</h2>
  <p>We may update this Privacy Policy from time to time. The "Last updated" date at the top of
  this page will reflect any changes.</p>

  <h2>8. Contact</h2>
  <p>For questions or concerns about this Privacy Policy or your data, contact:</p>
  <p><strong>Chatchai Satienpattanakul</strong><br>
  Email: <a href="mailto:chaisatien13@gmail.com">chaisatien13@gmail.com</a><br>
  Website: <a href="https://theta-flows.com">theta-flows.com</a></p>

  <footer>ThetaFlow &mdash; Private automated trading system &mdash;
  &copy; 2026 Chatchai Satienpattanakul</footer>
</body>
</html>""")


@router.get("/terms", response_class=HTMLResponse, include_in_schema=False)
async def terms_of_service():
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Terms of Service — ThetaFlow</title>
  <style>{_BASE_STYLE}</style>
</head>
<body>
  <h1>Terms of Service</h1>
  <p><strong>Last updated: September 2026</strong></p>

  <p>ThetaFlow is a private automated brokerage account management application operated by
  Chatchai Satienpattanakul. The application connects to a Charles Schwab brokerage account
  via API and may deliver browser push notifications when account activity occurs. These terms
  govern use of the application.</p>

  <h2>Program Description</h2>
  <p>ThetaFlow automates options income strategies (sell puts / covered calls) according to
  user-defined rules. Notifications about orders, positions, and monitor activity are delivered
  via browser push when configured.</p>

  <h2>Privacy Policy</h2>
  <p>Please review our Privacy Policy at
  <a href="https://theta-flows.com/privacy">https://theta-flows.com/privacy</a>.</p>

  <h2>Support Contact</h2>
  <p>For support or questions, contact the application owner directly at
  <a href="mailto:chaisatien13@gmail.com">chaisatien13@gmail.com</a>.</p>

  <h2>Disclaimer</h2>
  <p>ThetaFlow is a personal tool and does not constitute financial advice. All trading
  decisions are the sole responsibility of the account owner. Past performance does not
  guarantee future results.</p>

  <footer>ThetaFlow &mdash; Private automated trading system &mdash;
  &copy; 2026 Chatchai Satienpattanakul</footer>
</body>
</html>""")
