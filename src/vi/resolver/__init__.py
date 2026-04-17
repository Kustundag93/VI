"""Tag resolver: SEC EDGAR us-gaap fallback zincirleri."""
from vi.resolver.resolve import resolve, resolve_with_source
from vi.resolver.tag_chains import CONCEPTS, TAG_CHAINS

__all__ = ["resolve", "resolve_with_source", "CONCEPTS", "TAG_CHAINS"]
