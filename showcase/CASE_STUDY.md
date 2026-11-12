# Taste Profile

## Finding the idea I saved

I often remember an idea from an Instagram Reel long after I have forgotten the caption or creator. I built Taste Profile to make that idea easier to find again.

I designed two ways back in. Search starts with a remembered detail. The topic graph starts with an interest and shows which Reels share it. A Reel can belong to both its subject and the creative technique that made it worth saving, so it can surface through either route.

The personal workflow uses captions, speech, and on-screen text to suggest topics. It checks those suggestions against a consistent vocabulary and writes linked notes to Obsidian. A Supabase queue keeps media processing in a separate Python worker while the Next.js app on Vercel handles browsing.

The offline fictional showcase adapts those browsing ideas into a static site with 18 fictional examples across six topics. It builds its search, topic graph, and detail pages from a sample file. Try searching for "paper diffuser" or start at Lighting in the graph and follow the connections.
