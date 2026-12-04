# Banc carts. HEAD ne démarre pas : le passage à Spring Boot 2.0.4 (commit 16b28bc, 2020) a cassé le démarrage
# (spring-cloud-starter-zipkin 1.1.0 et simpleclient_spring_boot sont faits pour Spring Boot 1).
# Le banc annule ce commit (2 lignes), avant comme après : c'est le code de la dernière image publiée qui démarre.
FROM maven:3.9-eclipse-temurin-8 AS b
WORKDIR /src
COPY pom.xml .
RUN sed -i 's#<version>2.0.4.RELEASE</version>#<version>1.4.4.RELEASE</version>#' pom.xml && grep -q 1.4.4.RELEASE pom.xml
RUN mvn -q -B dependency:go-offline -DskipTests || true
COPY src src
RUN sed -i 's#itemRepository.findById(id).orElse(null)#itemRepository.findOne(id)#' src/main/java/works/weave/socks/cart/configuration/BeanConfiguration.java \
 && grep -q 'findOne(id)' src/main/java/works/weave/socks/cart/configuration/BeanConfiguration.java && mvn -q -B package -DskipTests
FROM eclipse-temurin:8-jre
COPY --from=b /src/target/carts.jar /app.jar
EXPOSE 80
ENTRYPOINT ["java", "-Djava.security.egd=file:/dev/urandom", "-jar", "/app.jar", "--port=80"]
