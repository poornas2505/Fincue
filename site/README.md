# BeeWise landing page

This folder holds the static marketing page (`index.html`). It is separate from the project documentation, which lives in [`docs/`](../docs/README.md). There is no build step: any static host can serve the folder as it is.

## Netlify

**Drag and drop**

1. Go to [Netlify Drop](https://app.netlify.com/drop).
2. Drag the `site/` folder onto the page. The site is live at a generated URL, which you can rename in the Netlify dashboard.

**Connect the repository** (redeploys on every push)

1. In the [Netlify dashboard](https://app.netlify.com/), choose **Add new site > Import an existing project** and pick this repository.
2. Set **Base directory** and **Publish directory** to `site`, and leave the build command empty.
3. Click **Deploy site**.

**CLI**

```bash
npm install -g netlify-cli
cd site
netlify deploy --prod
```

To use your own domain, open **Site settings > Domain management > Add custom domain** and follow the DNS instructions.

## GitHub Pages

GitHub Pages can only publish a branch from the repository root or from `/docs`, so this folder cannot be selected under "Deploy from a branch". To use Pages, set the Pages source to **GitHub Actions** and add a workflow that uploads the `site/` folder as the Pages artifact.
