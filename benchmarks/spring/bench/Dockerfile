# Contexte de build : benchmarks/spring/ (dépôt cloné dans spring-boot-realworld-example-app/). Le dépôt n'est pas modifié : métriques injectées dans la copie du build.
FROM eclipse-temurin:11-jdk AS build
WORKDIR /src
COPY spring-boot-realworld-example-app/ .
COPY bench/BenchMetrics.java src/main/java/io/spring/BenchMetrics.java
RUN sed -i "s#implementation 'org.springframework.boot:spring-boot-starter-web'#&\n    implementation 'org.springframework.boot:spring-boot-starter-actuator'\n    implementation 'io.micrometer:micrometer-registry-prometheus'\n    implementation 'net.ttddyy:datasource-proxy:1.8'#" build.gradle \
 && ./gradlew --no-daemon -q bootJar -x test -x spotlessCheck && cp build/libs/*SNAPSHOT.jar /app.jar

FROM eclipse-temurin:11-jre
COPY --from=build /app.jar /app.jar
WORKDIR /data
CMD ["java", "-Xmx512m", "-jar", "/app.jar"]
