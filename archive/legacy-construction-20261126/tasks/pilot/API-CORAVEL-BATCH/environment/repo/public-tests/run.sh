#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
dotnet restore Src/All.sln --configfile NuGet.Config -p:NuGetAudit=false --verbosity quiet
dotnet test Src/UnitTests/CoravelUnitTests/CoravelUnitTests.csproj --no-restore --verbosity quiet
dotnet test Src/UnitTests/MailerUnitTests/MailerUnitTests.csproj --no-restore --verbosity quiet
dotnet test Src/IntegrationTests/Tests/Tests.csproj --no-restore --verbosity quiet
dotnet run --project public-tests/PublicTests.csproj -- "$@"
