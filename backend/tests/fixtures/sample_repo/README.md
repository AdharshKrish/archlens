# Sample Commerce Platform

Sample multi-tier commerce application used to verify ArchLens deterministic analysis, drift detection, and multi-layer stitching.

## Services
- **backend**: FastAPI REST service managing users and orders.
- **frontend**: TypeScript API client consuming order and user endpoints.
- **postgres**: Primary relational datastore for `users` and `orders`.

## Architecture Notes
Authenticated customers create and inspect orders through JWT-protected endpoints. Order creation persists records into `orders` and publishes an `order.created` event.
