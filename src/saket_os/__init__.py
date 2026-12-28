"""The system behind AI with Saket."""

import warnings

# urllib3 comes with the article reader. It warns about a proxy type that nothing here uses.
warnings.filterwarnings("ignore", message="SOCKS support in urllib3")
