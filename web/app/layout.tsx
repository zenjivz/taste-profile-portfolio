import type { Metadata } from 'next';
import './globals.css';
import './demo-fonts.css';
import { ScrollLine } from './motion';

export const metadata: Metadata = {
  title: 'Taste Profile',
  description: 'Your reels, filed. Explore a read-only sample of Taste Profile.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {

  return (
    <html lang="en">
      <head>
        {/*
          Marks the document as scripted before first paint, which is what gates every
          reveal's hidden state. Inline and synchronous on purpose: set it any later and
          content flashes in at full opacity before dropping out to animate.
        */}
        <script
          dangerouslySetInnerHTML={{
            __html: `document.documentElement.classList.add('js')`,
          }}
        />
      </head>
      <body>
        <ScrollLine />
        <div className="shell">
          <header className="masthead">
            <div className="demo-wordmark">
              <a href="/" className="wordmark">Taste Profile</a>
              <span className="meta demo-mark">Read-only demo</span>
            </div>
            <nav className="nav meta">
              <a href="/status">Status</a>
              <a href="/search">Search</a>
              <a href="/digest">Digest</a>
              <a href="/graph">Graph</a>
              <a href="/things">Things</a>
            </nav>
          </header>

          {children}

          <footer className="colophon meta">
            <span>Taste Profile · Read-only demo</span>
            <span>
              <a href="https://github.com/zenjivz/taste-profile-portfolio" rel="noreferrer">Public source snapshot</a>
            </span>
          </footer>
        </div>
      </body>
    </html>
  );
}
