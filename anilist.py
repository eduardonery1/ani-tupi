"""
AniList API integration for ani-tupi
GraphQL client for tracking anime progress and fetching lists
"""

import json
import webbrowser
from pathlib import Path
from typing import Optional
import requests

# AniList API endpoints
ANILIST_API_URL = "https://graphql.anilist.co"
ANILIST_AUTH_URL = "https://anilist.co/api/v2/oauth/authorize"
ANILIST_TOKEN_URL = "https://anilist.co/api/v2/oauth/token"

# OAuth Config (using implicit grant - no client secret needed)
CLIENT_ID = 21576  # Public client ID for ani-tupi

# Token storage
TOKEN_FILE = Path.home() / ".local/state/ani-tupi/anilist_token.json"


class AniListClient:
    """GraphQL client for AniList API"""

    def __init__(self):
        self.token = self._load_token()

    def _load_token(self) -> Optional[str]:
        """Load access token from file"""
        if not TOKEN_FILE.exists():
            return None
        try:
            with open(TOKEN_FILE, "r") as f:
                data = json.load(f)
                return data.get("access_token")
        except Exception:
            return None

    def _save_token(self, token: str):
        """Save access token to file"""
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(TOKEN_FILE, "w") as f:
            json.dump({"access_token": token}, f)

    def is_authenticated(self) -> bool:
        """Check if user has valid token"""
        return self.token is not None

    def authenticate(self):
        """
        OAuth authentication flow using implicit grant
        Opens browser for user to authorize, token appears in URL fragment
        """
        # Generate auth URL - use anilist.co as redirect (it shows the token)
        auth_url = (
            f"{ANILIST_AUTH_URL}"
            f"?client_id={CLIENT_ID}"
            f"&redirect_uri=https://anilist.co/api/v2/oauth/pin"
            f"&response_type=token"
        )

        print("🔐 Autenticação AniList")
        print("=" * 50)
        print("\n1. Abrindo navegador para autenticação...")
        print(f"\nSe não abrir automaticamente, acesse:\n{auth_url}\n")

        # Open browser
        webbrowser.open(auth_url)

        print("2. Após clicar em 'Authorize':")
        print("   - Você verá uma página com seu access token")
        print("   - OU o token aparecerá na barra de endereço após o '#'")
        print("   - Exemplo: https://anilist.co/api/v2/oauth/pin#access_token=...")
        print("\n3. Copie APENAS o token (a sequência longa de caracteres)")
        print("   - Não copie '#access_token=' nem '&token_type=...'")
        print("   - Copie apenas a parte do meio\n")

        # Get token from user
        token_input = input("Cole o access_token aqui: ").strip()

        # Clean token (remove common mistakes)
        token = token_input
        if "access_token=" in token:
            # User copied the whole fragment
            token = token.split("access_token=")[1].split("&")[0]
        elif "#" in token:
            # User copied URL with fragment
            token = token.split("#")[1].split("&")[0]
            if "access_token=" in token:
                token = token.split("access_token=")[1]

        token = token.strip()

        if not token:
            print("❌ Token vazio. Autenticação cancelada.")
            return False

        # Validate token by fetching user info
        if self._validate_token(token):
            self._save_token(token)
            self.token = token
            print("✅ Autenticação bem-sucedida!")
            return True
        else:
            print("❌ Token inválido. Tente novamente.")
            print("   Certifique-se de copiar apenas o token, sem prefixos.")
            return False

    def _validate_token(self, token: str) -> bool:
        """Validate token by fetching viewer info"""
        query = """
        query {
            Viewer {
                id
                name
            }
        }
        """
        try:
            result = self._query(query, token=token)
            return result is not None and "Viewer" in result
        except Exception:
            return False

    def _query(self, query: str, variables: dict = None, token: str = None) -> dict:
        """
        Execute GraphQL query

        Args:
            query: GraphQL query string
            variables: Query variables
            token: Optional token override (for validation)

        Returns:
            Query result data
        """
        headers = {}
        use_token = token if token else self.token

        if use_token:
            headers["Authorization"] = f"Bearer {use_token}"

        response = requests.post(
            ANILIST_API_URL,
            json={"query": query, "variables": variables or {}},
            headers=headers,
        )

        if response.status_code != 200:
            raise Exception(f"Query failed with status {response.status_code}")

        result = response.json()

        if "errors" in result:
            raise Exception(f"GraphQL error: {result['errors']}")

        return result.get("data")

    def get_viewer_info(self) -> Optional[dict]:
        """Get authenticated user info"""
        if not self.is_authenticated():
            return None

        query = """
        query {
            Viewer {
                id
                name
                avatar {
                    medium
                }
            }
        }
        """

        try:
            result = self._query(query)
            return result.get("Viewer") if result else None
        except Exception:
            return None

    def get_trending(self, page: int = 1, per_page: int = 20) -> list[dict]:
        """
        Get trending anime

        Returns list of anime with: id, title, episodes, coverImage
        """
        query = """
        query ($page: Int, $perPage: Int) {
            Page(page: $page, perPage: $perPage) {
                media(type: ANIME, sort: TRENDING_DESC) {
                    id
                    title {
                        romaji
                        english
                        native
                    }
                    episodes
                    coverImage {
                        medium
                    }
                    averageScore
                    seasonYear
                }
            }
        }
        """

        variables = {"page": page, "perPage": per_page}

        try:
            result = self._query(query, variables)
            return result["Page"]["media"] if result else []
        except Exception as e:
            print(f"Erro ao buscar trending: {e}")
            return []

    def get_user_list(self, status: str, page: int = 1, per_page: int = 50) -> list[dict]:
        """
        Get user's anime list by status

        Args:
            status: CURRENT, PLANNING, COMPLETED, DROPPED, PAUSED, REPEATING
            page: Page number
            per_page: Items per page

        Returns list with: anime data + progress
        """
        if not self.is_authenticated():
            return []

        query = """
        query ($status: MediaListStatus, $page: Int, $perPage: Int) {
            Page(page: $page, perPage: $perPage) {
                mediaList(status: $status, type: ANIME) {
                    id
                    progress
                    media {
                        id
                        title {
                            romaji
                            english
                            native
                        }
                        episodes
                        coverImage {
                            medium
                        }
                        averageScore
                        seasonYear
                    }
                }
            }
        }
        """

        variables = {"status": status, "page": page, "perPage": per_page}

        try:
            result = self._query(query, variables)
            return result["Page"]["mediaList"] if result else []
        except Exception as e:
            print(f"Erro ao buscar lista {status}: {e}")
            return []

    def update_progress(self, anime_id: int, episode: int) -> bool:
        """
        Update anime progress

        Args:
            anime_id: AniList anime ID
            episode: Episode number (1-indexed)

        Returns:
            True if successful
        """
        if not self.is_authenticated():
            return False

        query = """
        mutation ($mediaId: Int, $progress: Int) {
            SaveMediaListEntry(mediaId: $mediaId, progress: $progress) {
                id
                progress
            }
        }
        """

        variables = {"mediaId": anime_id, "progress": episode}

        try:
            self._query(query, variables)
            return True
        except Exception as e:
            print(f"Erro ao atualizar progresso: {e}")
            return False

    def search_anime(self, query_text: str) -> list[dict]:
        """
        Search anime by title

        Returns list of anime matching query
        """
        query = """
        query ($search: String) {
            Page(perPage: 10) {
                media(type: ANIME, search: $search) {
                    id
                    title {
                        romaji
                        english
                        native
                    }
                    episodes
                    coverImage {
                        medium
                    }
                    averageScore
                    seasonYear
                }
            }
        }
        """

        variables = {"search": query_text}

        try:
            result = self._query(query, variables)
            return result["Page"]["media"] if result else []
        except Exception as e:
            print(f"Erro ao buscar anime: {e}")
            return []

    def format_title(self, title_obj: dict) -> str:
        """
        Format title object to single string
        Prefers: romaji > english > native
        """
        if title_obj.get("romaji"):
            return title_obj["romaji"]
        elif title_obj.get("english"):
            return title_obj["english"]
        else:
            return title_obj.get("native", "Unknown")


# Global client instance
anilist_client = AniListClient()
